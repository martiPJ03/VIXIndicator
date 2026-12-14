/// Why a request to the VIX backend failed.
enum VixServiceFailure {
  /// No connection, or the backend could not be reached.
  network,

  /// The backend did not answer in time.
  timeout,

  /// The backend answered, but has no VIX data yet (404 or 503).
  noData,

  /// The backend answered with a server error or an unreadable body.
  server,

  /// Too many requests (429).
  rateLimited,
}

class VixServiceException implements Exception {
  final VixServiceFailure failure;
  final String message;
  final int? statusCode;

  const VixServiceException(this.failure, this.message, {this.statusCode});

  @override
  String toString() => message;
}
