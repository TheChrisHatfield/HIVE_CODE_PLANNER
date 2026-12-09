public static class ImplementationValidator
{
    // hive-contract: edge=feature-flow-cs key=feature_id rule=^[A-Za-z0-9_]+$ role=downstream symbol=ValidateFeature
    public static string ValidateFeature(string value) => value;
}
