import 'data_status.dart';

class VixData {
  final double currentValue;

  /// Null when the backend has no earlier daily close to compare against.
  final double? valueChange;
  final double? valueChangePercent;
  final double? previousClose;

  /// When the value was observed at the exchange, in local time.
  final DateTime lastTradeTime;

  /// When the backend last fetched the value, in local time.
  final DateTime? lastUpdated;
  final DataStatus status;
  final bool isStale;

  VixData({
    required this.currentValue,
    required this.valueChange,
    required this.valueChangePercent,
    required this.lastTradeTime,
    this.previousClose,
    this.lastUpdated,
    this.status = DataStatus.current,
    this.isStale = false,
  });

  /// Parses a `GET /api/v1/vix/latest` response body.
  factory VixData.fromApiJson(Map<String, dynamic> json) {
    return VixData(
      currentValue: (json['value'] as num).toDouble(),
      valueChange: (json['change'] as num?)?.toDouble(),
      valueChangePercent: (json['change_percent'] as num?)?.toDouble(),
      previousClose: (json['previous_close'] as num?)?.toDouble(),
      lastTradeTime: DateTime.parse(json['timestamp'] as String).toLocal(),
      lastUpdated: DateTime.parse(json['last_updated'] as String).toLocal(),
      status: DataStatus.fromApiValue(json['status'] as String),
      isStale: json['is_stale'] as bool,
    );
  }
}
