import os
import pandas as pd
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import OneHotEncoder
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.metrics import accuracy_score, precision_recall_fscore_support, confusion_matrix, classification_report
import joblib


def main(data_path='data/training_data.csv', model_dir='models', random_state=42):
    df = pd.read_csv(data_path)

    # Selected features (per spec)
    features = [
        'distance_to_charger_km',
        'initial_soc_percent',
        'battery_capacity_kwh',
        'vehicle_efficiency_kwh_per_km',
        'charging_points',
        'operational_status',
        'nearby_alternative_chargers',
        'distance_to_next_charger_km',
        'traffic_factor'
    ]

    X = df[features].copy()
    y = df['risk_level'].copy()

    # Ensure types: numeric columns
    numeric_cols = [c for c in features if c != 'operational_status']
    # coerce numeric columns to numeric dtype to avoid boolean dtype issues
    X[numeric_cols] = X[numeric_cols].apply(pd.to_numeric, errors='coerce')
    # Ensure categorical column is object/string (avoid bool dtype issues with SimpleImputer)
    X['operational_status'] = X['operational_status'].astype(str)
    # operational_status is boolean currently; treat as categorical
    cat_cols = ['operational_status']

    # Preprocessing: impute numeric with median, encode categorical with OneHot
    numeric_transformer = Pipeline(steps=[
        ('imputer', SimpleImputer(strategy='median'))
    ])

    categorical_transformer = Pipeline(steps=[
        ('imputer', SimpleImputer(strategy='most_frequent')),
        ('onehot', OneHotEncoder(drop='if_binary', handle_unknown='ignore'))
    ])

    preprocessor = ColumnTransformer(
        transformers=[
            ('num', numeric_transformer, numeric_cols),
            ('cat', categorical_transformer, cat_cols)
        ]
    )

    # Classifier pipeline
    clf = Pipeline(steps=[
        ('preprocessor', preprocessor),
        ('classifier', RandomForestClassifier(n_estimators=200, random_state=random_state))
    ])

    # Train/test split (stratified)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=random_state
    )

    # Fit
    clf.fit(X_train, y_train)

    # Predict
    y_pred = clf.predict(X_test)
    y_proba = clf.predict_proba(X_test)

    # Metrics
    acc = accuracy_score(y_test, y_pred)
    p, r, f1, _ = precision_recall_fscore_support(y_test, y_pred, average='weighted')
    cm = confusion_matrix(y_test, y_pred, labels=clf.classes_)
    report = classification_report(y_test, y_pred)

    os.makedirs(model_dir, exist_ok=True)
    model_path = os.path.join(model_dir, 'ev_risk_model.pkl')
    preproc_path = os.path.join(model_dir, 'preprocessor.pkl')
    joblib.dump(clf, model_path)
    # Also save only the preprocessor for clarity
    joblib.dump(preprocessor, preproc_path)

    # Example prediction using first test row
    example_X = X_test.iloc[[0]]
    example_y = y_test.iloc[0]
    example_pred = clf.predict(example_X)[0]
    example_proba = clf.predict_proba(example_X)[0]

    print('Model training complete')
    print(f'Accuracy: {acc:.4f}')
    print(f'Precision (weighted): {p:.4f}')
    print(f'Recall (weighted): {r:.4f}')
    print(f'F1-score (weighted): {f1:.4f}')
    print('\nConfusion matrix (rows=true, cols=pred) with classes:')
    print(list(clf.classes_))
    print(cm)
    print('\nClassification report:\n')
    print(report)

    print('\nExample prediction:')
    print('Input features:')
    print(example_X.to_dict(orient='records')[0])
    print('Actual risk:', example_y)
    print('Predicted risk:', example_pred)
    print('Class probabilities:')
    for cls, prob in zip(clf.classes_, example_proba):
        print(f' - {cls}: {prob:.3f}')

    return {
        'model_path': model_path,
        'preprocessor_path': preproc_path,
        'accuracy': acc,
        'precision_weighted': p,
        'recall_weighted': r,
        'f1_weighted': f1,
        'confusion_matrix': cm.tolist(),
        'classes': list(clf.classes_)
    }


if __name__ == '__main__':
    result = main()
    import json
    print('\nSaved artifacts:')
    print(json.dumps(result, indent=2))
