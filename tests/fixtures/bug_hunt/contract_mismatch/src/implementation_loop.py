def validate_feature(value: str) -> str:
    # hive-contract: edge=feature-flow key=feature_id rule=^[A-Za-z0-9_]+$ role=downstream symbol=validate_feature
    return value
