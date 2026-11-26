import joblib
import pandas as pd


MODEL_PATH = 'models/ev_risk_model.pkl'

FEATURES = [
    'distance_to_charger_km',
    'initial_soc_percent',
    'battery_capacity_kwh',
    'vehicle_efficiency_kwh_per_km',
    'charging_points',
    'operational_status',
    'nearby_alternative_chargers',
    'distance_to_next_charger_km',
    'traffic_factor',
]


SCENARIOS = {
    'Clearly low risk': {
        'distance_to_charger_km': 4.0,
        'initial_soc_percent': 85.0,
        'battery_capacity_kwh': 8.0,
        'vehicle_efficiency_kwh_per_km': 0.04,
        'charging_points': 3,
        'operational_status': 'True',
        'nearby_alternative_chargers': 4,
        'distance_to_next_charger_km': 6.0,
        'traffic_factor': 1.0,
    },
    'Clearly high risk': {
        'distance_to_charger_km': 70.0,
        'initial_soc_percent': 12.0,
        'battery_capacity_kwh': 3.0,
        'vehicle_efficiency_kwh_per_km': 0.06,
        'charging_points': 1,
        'operational_status': 'True',
        'nearby_alternative_chargers': 0,
        'distance_to_next_charger_km': 55.0,
        'traffic_factor': 1.3,
    },
    'Medium borderline': {
        'distance_to_charger_km': 25.0,
        'initial_soc_percent': 45.0,
        'battery_capacity_kwh': 6.0,
        'vehicle_efficiency_kwh_per_km': 0.05,
        'charging_points': 1,
        'operational_status': 'True',
        'nearby_alternative_chargers': 0,
        'distance_to_next_charger_km': 20.0,
        'traffic_factor': 1.2,
    },
    'Charger unavailable': {
        'distance_to_charger_km': 12.0,
        'initial_soc_percent': 65.0,
        'battery_capacity_kwh': 7.0,
        'vehicle_efficiency_kwh_per_km': 0.04,
        'charging_points': 2,
        'operational_status': 'False',
        'nearby_alternative_chargers': 0,
        'distance_to_next_charger_km': 25.0,
        'traffic_factor': 1.1,
    },
}


def inspect_model(model):
    print('Saved model type:', type(model).__name__)
    print('Pipeline steps:', list(model.named_steps.keys()))
    print('Contains preprocessing:', 'preprocessor' in model.named_steps)
    print('Contains classifier:', 'classifier' in model.named_steps)
    print('Model classes:', list(model.classes_))
    print('Has predict():', hasattr(model, 'predict'))
    print('Has predict_proba():', hasattr(model, 'predict_proba'))


def main():
    model = joblib.load(MODEL_PATH)
    inspect_model(model)

    print('\nPrediction tests')
    for name, values in SCENARIOS.items():
        input_frame = pd.DataFrame([values], columns=FEATURES)
        predicted = model.predict(input_frame)[0]
        probabilities = model.predict_proba(input_frame)[0]

        print(f'\n--- {name} ---')
        print('Input features:')
        for feature in FEATURES:
            print(f'  {feature}: {values[feature]}')
        print('Predicted risk:', predicted)
        print('Class probabilities (model class order):')
        for class_name, probability in zip(model.classes_, probabilities):
            print(f'  {class_name}: {probability:.4f}')


if __name__ == '__main__':
    main()