# Algorithm: K-means clustering
# Number of clusters: 3 (provisional)
# Features: 11
# Dataset: 500 unique invoices
# Anomaly method: distance from assigned centroid
# Threshold: 95th percentile, calculated separately per cluster
# Flagged invoices: 27 (5.4%)
# Silhouette score for K=3: approximately 0.301

# 1. Imports
import pandas as pd
import numpy as np

from sklearn.cluster import KMeans
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import silhouette_score
import matplotlib.pyplot as plt
from ml.src.data.pipeline import run_pipeline
from ml.src.data.feature_engineering import create_invoice_features
from sklearn.decomposition import PCA


# 2. Configuration
# Define the selected K-means features
# Define number of clusters (initially experiment with k=3)

KMEANS_FEATURES = [
    "exceeds_po_amount",
    "exceeds_monthly_category_budget",
    "employee_authorized_at_submission",
    "vendor_bank_validity_at_submission",
    "total_submission_attempts",
    "resubmission_count",
    "vendor_average_invoice_amount",
    "vendor_amount_deviation",
    "vendor_invoice_frequency",
    "bank_account_relationship_age",
    "po_amount_deviation"
]

RANDOM_STATE = 42
# 3. Load data
# Run the data pipeline
# Generate processed invoice features
def load_data():
    results = run_pipeline()

    processed_invoices = create_invoice_features(
        results["cleaned_tables"]
    )

    return processed_invoices

# 4. Prepare invoice-level dataset
# Sort by submission number
# Keep only the first submission per invoice
def prepare_invoice_data(processed_invoices):

    kmeans_data = (
        processed_invoices
        .sort_values("submission_number")
        .drop_duplicates(subset="invoice_id", keep="first")
        .copy()
    )

    return kmeans_data

# 5. Select features
# Keep only the selected K-means features
# Remove constant features
def select_features(kmeans_data):

    X = kmeans_data[KMEANS_FEATURES].copy()

    return X

# 6. Handle missing values
# Impute missing numerical values

def handle_missing_values(X):

    imputer = SimpleImputer(strategy="median")

    X_imputed = imputer.fit_transform(X)

    X_imputed = pd.DataFrame(
        X_imputed,
        columns=X.columns,
        index=X.index
    )

    return X_imputed, imputer

# 7. Scale features
# Standardize numerical features


def standardize_numerical_features(X):

    scaler = StandardScaler()

    X_scaled = scaler.fit_transform(X)


    return X_scaled, scaler



# 8. Train K-means
# Initialize the KMeans model
# Fit the model to the prepared data

def fit_kmeans(data, n_clusters):
    kmeans_model = KMeans(
        n_clusters=n_clusters,
        init='k-means++',
        n_init=10,
        max_iter=300,
        random_state=RANDOM_STATE
    )

    kmeans_model.fit(data)
    return kmeans_model


def evaluate_cluster_options(X):
    inertias = []
    silhouette_scores = {}
    k_range = range(1, 10)

    for k in k_range:
        km = fit_kmeans(X, n_clusters=k)
        inertias.append(km.inertia_)

        if k >= 2:
            score = silhouette_score(X, km.labels_)
            silhouette_scores[k] = score

    return inertias, k_range, silhouette_scores


# 9. Generate results
# Assign each invoice its cluster
# Calculate distance from its assigned cluster center

def visualize_elbow_curve(inertias, k_range):

    plt.figure(figsize=(8, 5))

    plt.plot(k_range, inertias, marker="o")

    plt.title("K-means Elbow Method")
    plt.xlabel("Number of Clusters (K)")
    plt.ylabel("Inertia")

    plt.xticks(k_range)
    plt.grid(True)

    plt.show()




def run_evaluation(show_visualizations=False):
    processed_invoices = load_data()
    kmeans_data = prepare_invoice_data(processed_invoices)

    X = select_features(kmeans_data=kmeans_data)
    X_imputed, imputer = handle_missing_values(X=X)
    X_scaled, scaler = standardize_numerical_features(X=X_imputed)

    inertias, k_range, silhouette_scores = evaluate_cluster_options(X=X_scaled)

    if show_visualizations:
        visualize_elbow_curve(inertias, k_range)

    return {
        "kmeans_data": kmeans_data,
        "X_scaled": X_scaled,
        "imputer": imputer,
        "scaler": scaler,
        "inertias": inertias,
        "k_range": k_range,
        "silhouette_scores": silhouette_scores
    }


def train_final_model(evaluation):

    final_model = fit_kmeans(
        data=evaluation["X_scaled"],
        n_clusters=3
    )


    return final_model


def assign_invoices(evaluation, final_model):

    # 1. Get the invoice-level dataset
    data = evaluation["kmeans_data"]

    # 2. Get the cluster assignments
    labels = final_model.labels_

    # 3. Combine invoice IDs and cluster labels
    df = pd.DataFrame({
        "invoice_id": data["invoice_id"].to_numpy(),
        "cluster": labels
    })

    # 4. Return the results
    return df

def calculate_centroid_distances(evaluation, final_model, assigned_invoices):

    # 1. Get the scaled invoice features
    features = evaluation["X_scaled"]

    # 2. Get the cluster assignments
    cluster_assignments = assigned_invoices["cluster"].to_numpy()

    # 3. Calculate distances between every invoice and every cluster centroid
    all_distances = final_model.transform(features)

    # 4. Select the distance corresponding to each invoice's assigned cluster
    assigned_distances = all_distances[
        range(len(cluster_assignments)),
        cluster_assignments
    ]

    # 5. Add centroid distances to assigned_invoices
    assigned_invoices["centroid_distance"] = assigned_distances

    # 6. Return the updated results
    return assigned_invoices

def analyze_clusters(evaluation, final_model, assigned_invoices):

    # 1. Get the invoice-level dataset
    data = evaluation["kmeans_data"]

    # 2. Add cluster assignments
    merged_invoices = pd.merge(
        data,
        assigned_invoices,
        on="invoice_id",
        how="inner"
    )

    # 3. Count invoices in each cluster
    invoice_count = merged_invoices.groupby("cluster").size()

    # 4. Calculate average numerical feature values
    cluster_profiles = merged_invoices.groupby("cluster").mean(numeric_only=True)

    # 5. Return cluster analysis results
    return {
        "cluster_sizes": invoice_count,
        "cluster_profiles": cluster_profiles
    }

def calculate_cluster_thresholds(assigned_invoices):
    """Calculate the existing 95th-percentile anomaly threshold per cluster."""
    thresholds = (
        assigned_invoices
        .groupby("cluster")["centroid_distance"]
        .quantile(0.95)
    )
    return {int(cluster): float(threshold) for cluster, threshold in thresholds.items()}


def identify_anomalies(assigned_invoices):

    # 2. Sort invoices by centroid distance (highest to lowest)

    assigned_invoices = assigned_invoices.sort_values(by="centroid_distance", ascending=False)

    # 3. Examine the distribution of centroid distances

    print(assigned_invoices["centroid_distance"].describe())

    plt.hist(assigned_invoices["centroid_distance"], bins=20)
    plt.xlabel("Centroid Distance")
    plt.ylabel("Number of Invoices")
    plt.title("Distribution of Centroid Distances")
    plt.show()

    # 4. Determine an appropriate anomaly threshold

    thresholds = (
        assigned_invoices
        .groupby("cluster")["centroid_distance"]
        .quantile(0.95)
    )

    # 5. Flag invoices whose centroid distance exceeds the threshold

    assigned_invoices["threshold"] = (
        assigned_invoices["cluster"].map(thresholds)
    )

    assigned_invoices["is_anomaly"] = (
        assigned_invoices["centroid_distance"]
        > assigned_invoices["threshold"]
    )

    # 6. Return the updated invoice results
    return assigned_invoices

def visualize_clusters(evaluation, anomaly_results):

    # 1. Get scaled features
    X_scaled = evaluation["X_scaled"]

    # 2. Align results with the original invoice order
    plot_data = evaluation["kmeans_data"][["invoice_id"]].merge(
        anomaly_results[
            ["invoice_id", "cluster", "is_anomaly"]
        ],
        on="invoice_id",
        how="left"
    )

    # 3. Reduce features to 2 dimensions
    pca = PCA(n_components=2)
    X_pca = pca.fit_transform(X_scaled)

    # 4. Plot all invoices by cluster
    plt.figure(figsize=(10, 6))

    plt.scatter(
        X_pca[:, 0],
        X_pca[:, 1],
        c=plot_data["cluster"],
        cmap="viridis",
        alpha=0.6,
        label="Invoices"
    )

    # 5. Highlight anomalies
    anomalies = plot_data["is_anomaly"].to_numpy()

    plt.scatter(
        X_pca[anomalies, 0],
        X_pca[anomalies, 1],
        color="red",
        marker="X",
        s=100,
        label="Anomalies"
    )

    plt.xlabel("Principal Component 1")
    plt.ylabel("Principal Component 2")
    plt.title("K-means Clusters with Anomaly Detection")
    plt.legend()
    plt.show()


