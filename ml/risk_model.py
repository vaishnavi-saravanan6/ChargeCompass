"""Load and query the saved ChargeCompass Random Forest Pipeline."""

from pathlib import Path

import joblib
import pandas as pd

from .feature_engineering import MODEL_FEATURES


DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[1] / 'models' / 'ev_risk_model.pkl'


def load_risk_model(model_path=None):
    path = Path(model_path) if model_path else DEFAULT_MODEL_PATH
    model = joblib.load(path)
    if not hasattr(model, 'predict') or not hasattr(model, 'predict_proba'):
        raise TypeError('Saved risk model must provide predict() and predict_proba()')
    if not hasattr(model, 'classes_'):
        raise TypeError('Saved risk model must expose classes_ for probability mapping')
    return model


def predict_risk(model, model_features):
    """Return prediction and probabilities mapped using the model class order."""
    frame = pd.DataFrame([model_features], columns=MODEL_FEATURES)
    prediction = model.predict(frame)[0]
    probabilities = model.predict_proba(frame)[0]
    return {
        'risk_level': str(prediction),
        'probabilities': {
            str(class_name): float(probability)
            for class_name, probability in zip(model.classes_, probabilities)
        },
        'class_order': [str(class_name) for class_name in model.classes_],
    }