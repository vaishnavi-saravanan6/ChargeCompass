"""
Training script placeholder for the EV risk model.
This will generate or load training data, train a classifier, and persist model + preprocessor.
"""

from sklearn.ensemble import GradientBoostingClassifier
import joblib


def train(X, y):
    model = GradientBoostingClassifier(n_estimators=50, random_state=42)
    model.fit(X, y)
    return model
