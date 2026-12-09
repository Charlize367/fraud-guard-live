# 1. Imports
import pandas as pd
import os
import psycopg2
from ml.src.data.feature_engineering import create_invoice_features
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split
from sklearn.linear_model import LogisticRegression
from ml.src.data.pipeline import run_pipeline
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix,
    classification_report
)
import matplotlib.pyplot as plt
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    RocCurveDisplay,
    PrecisionRecallDisplay
)

# 2. Configuration
LOGISTIC_REGRESSION_FEATURES = [
    "exceeds_po_amount",
    "exceeds_monthly_category_budget",
    "employee_authorized_at_submission",
    "vendor_bank_validity_at_submission",
    "vendor_average_invoice_amount",
    "vendor_amount_deviation",
    "vendor_invoice_frequency",
    "bank_account_relationship_age",
    "po_amount_deviation"
]


# 3. Load data
def load_data():
    results = run_pipeline()

    processed_invoices = create_invoice_features(
        results["cleaned_tables"]
    )

    return processed_invoices

def load_investigation_labels():

    connection = psycopg2.connect(
        dbname=os.getenv("PGDATABASE", "fraud_guard_live"),
        user=os.getenv("PGUSER", "liz"),
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        password=os.getenv("PGPASSWORD")
    )

    try:
        query = """
            SELECT
                company_id,
                invoice_id,
                fraud_outcome
            FROM invoice_fraud_investigations
            WHERE investigation_status = 'COMPLETED'
              AND fraud_outcome IN (
                  'CONFIRMED_FRAUD',
                  'LEGITIMATE'
              )
        """

        labels = pd.read_sql_query(query, connection)

    finally:
        connection.close()

    return labels


# 4. Prepare invoice data
def prepare_invoice_data(processed_invoices):

    data = (
        processed_invoices
        .sort_values("submission_number")
        .drop_duplicates(
            subset=["company_id", "invoice_id"],
            keep="first"
        )
        .copy()
    )

    return data

def prepare_training_data(data):

    # 1. Load completed investigation outcomes
    labels = load_investigation_labels()

    # 2. Convert outcomes into binary labels
    labels["is_fraud"] = labels["fraud_outcome"].map({
        "CONFIRMED_FRAUD": 1,
        "LEGITIMATE": 0
    })

    # 3. Join features and labels
    training_data = data.merge(
        labels[["company_id", "invoice_id", "is_fraud"]],
        on=["company_id", "invoice_id"],
        how="inner",
        validate="one_to_one"
    )

    return training_data

# 5. Select features and target
def select_features(data):

    X = data[LOGISTIC_REGRESSION_FEATURES].copy()

    return X


# 6. Handle missing values
def handle_missing_values(X_train, X_test):

    imputer = SimpleImputer(strategy="median")

    # Learn median values from training data
    X_train_imputed = imputer.fit_transform(X_train)

    # Apply the same median values to testing data
    X_test_imputed = imputer.transform(X_test)

    # Convert back to DataFrames
    X_train_imputed = pd.DataFrame(
        X_train_imputed,
        columns=X_train.columns,
        index=X_train.index
    )

    X_test_imputed = pd.DataFrame(
        X_test_imputed,
        columns=X_test.columns,
        index=X_test.index
    )

    return X_train_imputed, X_test_imputed, imputer


# 7. Split training and testing data
def split_data(X, y):
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, 
        test_size=0.2,      # 20% for testing, 80% for training
        random_state=42,     # Ensures you get the same split every time you run the code
        stratify=y
    )   

    return X_train, X_test, y_train, y_test


# 8. Standardize features
def standardize_features(X_train, X_test):
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)

    return X_train_scaled, X_test_scaled, scaler


# 9. Train Logistic Regression
def train_model(X_train, y_train):
    model = LogisticRegression()
    model.fit(X_train, y_train)

    return model


# 10. Make predictions
def predict(X_test, model):
    predictions = model.predict(X_test)
    fraud_column = list(model.classes_).index(1)
    probabilities = model.predict_proba(X_test)[:, fraud_column]

    return predictions, probabilities


# 11. Evaluate model
def evaluate_model(y_test, predictions):

    # 1. Individual metrics
    accuracy = accuracy_score(y_test, predictions)
    precision = precision_score(y_test, predictions)
    recall = recall_score(y_test, predictions)
    f1 = f1_score(y_test, predictions)

    # 2. Confusion matrix
    cm = confusion_matrix(y_test, predictions)

    # 3. Classification report
    report = classification_report(y_test, predictions)

    return {
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "f1_score": f1,
        "confusion_matrix": cm,
        "classification_report": report
    }

def visualize_model(model, X_test_scaled, y_test):

    # 1. Confusion Matrix
    ConfusionMatrixDisplay.from_estimator(
        model,
        X_test_scaled,
        y_test,
        display_labels=["Legitimate", "Fraud"],
        cmap="Blues"
    )
    plt.title("Logistic Regression - Confusion Matrix")
    plt.tight_layout()
    plt.show()

    # 2. ROC Curve
    RocCurveDisplay.from_estimator(
        model,
        X_test_scaled,
        y_test
    )
    plt.title("Logistic Regression - ROC Curve")
    plt.tight_layout()
    plt.show()

    # 3. Precision-Recall Curve
    PrecisionRecallDisplay.from_estimator(
        model,
        X_test_scaled,
        y_test
    )
    plt.title("Logistic Regression - Precision-Recall Curve")
    plt.tight_layout()
    plt.show()

# 12. Run pipeline
def run_logistic_regression_pipeline(show_visualizations=False):

    # 1. Load data
    processed_invoices = load_data()

    # 2. Prepare invoice data
    data = prepare_invoice_data(processed_invoices)

   # 3. Join invoice features with investigation labels
    training_data = prepare_training_data(data)

    # 4. Separate features and target
    X = select_features(training_data)
    y = training_data["is_fraud"]

    # 5. Split training and testing data
    X_train, X_test, y_train, y_test = split_data(X, y)

    # 6. Handle missing values
    X_train_imputed, X_test_imputed, imputer = handle_missing_values(
        X_train, X_test
    )

    # 7. Standardize features
    X_train_scaled, X_test_scaled, scaler = standardize_features(
        X_train_imputed, X_test_imputed
    )

    # 8. Train Logistic Regression
    model = train_model(X_train_scaled, y_train)

    # 9. Make predictions
    predictions, probabilities = predict(X_test_scaled, model)

    # 10. Evaluate model
    evaluation = evaluate_model(y_test, predictions)

    if show_visualizations:
        visualize_model(model, X_test_scaled, y_test)

    return {
        "model": model,
        "imputer": imputer,
        "scaler": scaler,
        "feature_names": list(LOGISTIC_REGRESSION_FEATURES),
        "evaluation": evaluation,
        "predictions": predictions,
        "probabilities": probabilities,
        "X_test": X_test,
        "y_test": y_test
    }