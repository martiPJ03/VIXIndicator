class VixHistoryPoint {
  final DateTime date;
  final double open;
  final double high;
  final double low;
  final double close;

  VixHistoryPoint({
    required this.date,
    required this.open,
    required this.high,
    required this.low,
    required this.close,
  });

  /// Parses one candle of a `GET /api/v1/vix/history` response.
  ///
  /// Intraday candles carry a UTC `timestamp`, converted here to local time.
  /// Daily candles carry a `date` (`YYYY-MM-DD`), kept as a calendar date
  /// with no timezone conversion, which could move it by a day.
  factory VixHistoryPoint.fromApiJson(Map<String, dynamic> json) {
    final hasTimestamp = json.containsKey('timestamp');
    final hasDate = json.containsKey('date');
    if (hasTimestamp == hasDate) {
      throw FormatException(
        'A history candle needs exactly one of timestamp or date: $json',
      );
    }

    final DateTime pointTime;
    if (hasTimestamp) {
      pointTime = DateTime.parse(json['timestamp'] as String).toLocal();
    } else {
      final dateParts = (json['date'] as String).split('-');
      if (dateParts.length != 3) {
        throw FormatException('Malformed history date: ${json['date']}');
      }
      pointTime = DateTime(
        int.parse(dateParts[0]),
        int.parse(dateParts[1]),
        int.parse(dateParts[2]),
      );
    }

    return VixHistoryPoint(
      date: pointTime,
      open: (json['open'] as num).toDouble(),
      high: (json['high'] as num).toDouble(),
      low: (json['low'] as num).toDouble(),
      close: (json['close'] as num).toDouble(),
    );
  }
}
