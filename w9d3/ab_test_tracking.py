import json
import math
import tempfile
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATASET = BASE_DIR.parent / "da_b2b_orders.csv"
DEFAULT_DB = BASE_DIR / "mlflow.db"
DEFAULT_ARTIFACTS = BASE_DIR / "mlruns"
SUMMARY_FILE = BASE_DIR / "ab_test_summary.json"

EXPERIMENT_NAME = "CIA_DA_AB_Test_Tracking"
AB_TEST_ID = "ab_export_profit_v1"

NUMERIC_FEATURES = [
    "order_quantity",
    "order_value_inr_booked",
    "cogs_inr",
    "shipping_cost_inr",
    "customs_handling_inr",
    "transit_days",
    "compliance_delay_days",
    "fx_drift_pct",
]

CATEGORICAL_FEATURES = [
    "shipping_mode",
    "origin_port",
    "settlement_currency",
    "compliance_status",
]

TARGET_COL = "gross_profit_inr"


def load_data(csv_path: Path = DEFAULT_DATASET):
    df = pd.read_csv(csv_path)
    df.columns = [str(c).strip() for c in df.columns]
    df["fx_drift_pct"] = (
        (df["settlement_fx_rate"] - df["booking_fx_rate"])
        / df["booking_fx_rate"].replace(0, np.nan)
    ).fillna(0.0) * 100.0

    needed = ["order_id"] + NUMERIC_FEATURES + CATEGORICAL_FEATURES + [TARGET_COL]
    clean = df[needed].dropna(subset=[TARGET_COL]).copy()
    return clean


def build_pipeline(estimator):
    num_pipe = Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())])
    cat_pipe = Pipeline([("imputer", SimpleImputer(strategy="most_frequent")), ("encoder", OneHotEncoder(handle_unknown="ignore"))])
    prep = ColumnTransformer([("num", num_pipe, NUMERIC_FEATURES), ("cat", cat_pipe, CATEGORICAL_FEATURES)])
    return Pipeline([("prep", prep), ("model", estimator)])


def evaluate_variant(model, X_eval: pd.DataFrame, y_eval: pd.Series):
    preds = model.predict(X_eval)
    abs_err = np.abs(y_eval.values - preds)
    pct_err = abs_err / np.maximum(np.abs(y_eval.values), 1.0)
    within_10pct = (pct_err <= 0.10).astype(float)

    return {
        "preds": preds,
        "abs_err": abs_err,
        "within_10pct": within_10pct,
        "sample_size": int(len(y_eval)),
        "mae_inr": round(float(mean_absolute_error(y_eval, preds)), 2),
        "rmse_inr": round(float(math.sqrt(mean_squared_error(y_eval, preds))), 2),
        "r2_score": round(float(r2_score(y_eval, preds)), 4),
        "within_10pct_rate": round(float(within_10pct.mean()) * 100.0, 2),
    }


def run_ab_test(
    csv_path: Path = DEFAULT_DATASET,
    db_path: Path = DEFAULT_DB,
    artifacts_dir: Path = DEFAULT_ARTIFACTS,
    summary_path: Path = SUMMARY_FILE,
    alpha: float = 0.05,
):
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    tracking_uri = f"sqlite:///{db_path.resolve().as_posix()}"
    mlflow.set_tracking_uri(tracking_uri)

    if mlflow.get_experiment_by_name(EXPERIMENT_NAME) is None:
        mlflow.create_experiment(EXPERIMENT_NAME, artifact_location=artifacts_dir.resolve().as_uri())
    mlflow.set_experiment(EXPERIMENT_NAME)

    df = load_data(csv_path)
    feature_cols = NUMERIC_FEATURES + CATEGORICAL_FEATURES

    # Hold out 40% of orders for live A/B split simulation (20% Variant A, 20% Variant B)
    train_df, ab_df = train_test_split(df, test_size=0.4, random_state=42)
    group_a_df, group_b_df = train_test_split(ab_df, test_size=0.5, random_state=42)

    X_train, y_train = train_df[feature_cols], train_df[TARGET_COL].astype(float)

    model_a = build_pipeline(Ridge(alpha=10.0, random_state=42))
    model_b = build_pipeline(GradientBoostingRegressor(n_estimators=150, learning_rate=0.08, max_depth=4, random_state=42))

    model_a.fit(X_train, y_train)
    model_b.fit(X_train, y_train)

    res_a = evaluate_variant(model_a, group_a_df[feature_cols], group_a_df[TARGET_COL].astype(float))
    res_b = evaluate_variant(model_b, group_b_df[feature_cols], group_b_df[TARGET_COL].astype(float))

    # Two-sided Welch t-test on per-order absolute prediction errors between Variant A and Variant B
    t_stat, p_value = stats.ttest_ind(res_a["abs_err"], res_b["abs_err"], equal_var=False)
    t_stat = round(float(t_stat), 4)
    p_value = round(float(p_value), 6)

    mae_diff = round(res_a["mae_inr"] - res_b["mae_inr"], 2)
    acc_uplift = round(res_b["within_10pct_rate"] - res_a["within_10pct_rate"], 2)
    significant = bool(p_value < alpha)

    if significant:
        winner = "variant_B_treatment" if res_b["mae_inr"] < res_a["mae_inr"] else "variant_A_control"
    else:
        winner = "no_significant_difference_keep_A"

    with mlflow.start_run(run_name=f"ab_test_{AB_TEST_ID}") as parent_run:
        mlflow.set_tags(
            {
                "ab_test_id": AB_TEST_ID,
                "dataset": csv_path.name,
                "split_ratio": "50/50",
                "run_role": "ab_parent_summary",
            }
        )
        mlflow.log_params(
            {
                "alpha": alpha,
                "train_size": len(train_df),
                "total_ab_traffic": len(ab_df),
                "variant_A_model": "Ridge(alpha=10.0)",
                "variant_B_model": "GradientBoostingRegressor(n_estimators=150, max_depth=4)",
            }
        )
        mlflow.log_metrics(
            {
                "welch_t_stat": t_stat,
                "p_value": p_value,
                "mae_reduction_b_over_a_inr": mae_diff,
                "within_10pct_uplift_pct": acc_uplift,
                "is_significant": int(significant),
            }
        )
        mlflow.set_tag("decision", winner)

        variant_specs = [
            ("variant_A_control", "A", "control", "Ridge(alpha=10.0)", group_a_df, res_a),
            ("variant_B_treatment", "B", "treatment", "GradientBoostingRegressor", group_b_df, res_b),
        ]
        child_runs = {}

        for run_name, variant_code, role, algo, g_df, res in variant_specs:
            with mlflow.start_run(run_name=run_name, nested=True) as child:
                mlflow.set_tags(
                    {
                        "ab_test_id": AB_TEST_ID,
                        "variant": variant_code,
                        "role": role,
                        "run_role": "ab_variant",
                    }
                )
                mlflow.log_params(
                    {
                        "algorithm": algo,
                        "traffic_pct": 50.0,
                        "sample_size": res["sample_size"],
                    }
                )
                mlflow.log_metrics(
                    {
                        "mae_inr": res["mae_inr"],
                        "rmse_inr": res["rmse_inr"],
                        "r2_score": res["r2_score"],
                        "within_10pct_rate": res["within_10pct_rate"],
                    }
                )
                child_runs[variant_code] = {
                    "run_id": child.info.run_id,
                    "run_name": run_name,
                    "algorithm": algo,
                    "sample_size": res["sample_size"],
                    "mae_inr": res["mae_inr"],
                    "rmse_inr": res["rmse_inr"],
                    "r2_score": res["r2_score"],
                    "within_10pct_rate": res["within_10pct_rate"],
                }

        # Log combined A/B evaluation table as an artifact on the parent run
        rows_a = pd.DataFrame(
            {
                "order_id": group_a_df["order_id"].values,
                "variant": "A_control",
                "actual_gross_profit_inr": group_a_df[TARGET_COL].values,
                "predicted_gross_profit_inr": np.round(res_a["preds"], 2),
                "abs_error_inr": np.round(res_a["abs_err"], 2),
            }
        )
        rows_b = pd.DataFrame(
            {
                "order_id": group_b_df["order_id"].values,
                "variant": "B_treatment",
                "actual_gross_profit_inr": group_b_df[TARGET_COL].values,
                "predicted_gross_profit_inr": np.round(res_b["preds"], 2),
                "abs_error_inr": np.round(res_b["abs_err"], 2),
            }
        )
        ab_table = pd.concat([rows_a, rows_b], ignore_index=True)

        with tempfile.TemporaryDirectory() as tmpdir:
            csv_out = Path(tmpdir) / "ab_test_results.csv"
            ab_table.to_csv(csv_out, index=False)
            mlflow.log_artifact(str(csv_out), artifact_path="ab_analysis")

        parent_run_id = parent_run.info.run_id

    summary = {
        "tracking_uri": tracking_uri,
        "experiment_name": EXPERIMENT_NAME,
        "ab_test_id": AB_TEST_ID,
        "parent_run_id": parent_run_id,
        "alpha": alpha,
        "statistical_test": {
            "method": "Welch two-sample t-test on absolute error",
            "t_statistic": t_stat,
            "p_value": p_value,
            "is_significant": significant,
            "mae_reduction_b_over_a_inr": mae_diff,
            "within_10pct_uplift_pct": acc_uplift,
            "decision": winner,
        },
        "variants": child_runs,
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    out = run_ab_test()
    st = out["statistical_test"]
    print(f"A/B Test: {out['ab_test_id']} (experiment: {out['experiment_name']})")
    for code, v in out["variants"].items():
        print(
            f"Variant {code} ({v['algorithm']}): n={v['sample_size']}, "
            f"MAE={v['mae_inr']}, RMSE={v['rmse_inr']}, R2={v['r2_score']}, "
            f"Within10%={v['within_10pct_rate']}%"
        )
    print(
        f"Welch t-test: t={st['t_statistic']}, p={st['p_value']}, "
        f"significant={st['is_significant']}, decision={st['decision']}"
    )
