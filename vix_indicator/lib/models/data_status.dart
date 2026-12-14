/// How fresh the latest value is, as reported by the backend.
enum DataStatus {
  current,
  delayed,
  stale,
  unavailable;

  /// Parses the API's `status` string.
  ///
  /// An unknown value is treated as [stale], so that a status added to the
  /// backend later makes the app cautious instead of crashing it.
  static DataStatus fromApiValue(String value) {
    for (final status in DataStatus.values) {
      if (status.name == value) {
        return status;
      }
    }
    return DataStatus.stale;
  }
}
