import 'dart:async';
import 'package:flutter/material.dart';
import 'package:fl_chart/fl_chart.dart';
import '../theme/theme.dart';
import '../models/data_status.dart';
import '../models/vix_data.dart';
import '../models/vix_history_point.dart';
import '../services/vix_service.dart';
import '../services/vix_history_service.dart';
import '../services/history_range_storage_service.dart';

class VixHomePage extends StatefulWidget {
  const VixHomePage({
    super.key, 
    required this.title,
    this.onChartInteractionChanged,
    this.vixService,
    this.vixHistoryService,
  });

  final String title;
  final VixService? vixService;
  final VixHistoryService? vixHistoryService;
  final ValueChanged<bool>? onChartInteractionChanged;

  @override
  State<VixHomePage> createState() => _VixHomePageState();
}

class _VixHomePageState extends State<VixHomePage> {
  late final VixService _vixService = widget.vixService ?? VixService();
  VixData? _vixData;
  String? _error;
  Timer? _pollTimer;

  late final VixHistoryService _vixHistoryService =
      widget.vixHistoryService ?? VixHistoryService();
  List<VixHistoryPoint> _chartPoints = [];
  ChartRange _selectedRange = ChartRange.week;
  bool _isLoadingHistory = false;
  String? _historyError;

  @override
  void initState() {
    super.initState();
    _fetchVix();
    _pollTimer = Timer.periodic(const Duration(seconds: 60), (_) => _fetchVix());
    _initializeHistory();
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    super.dispose();
  }

  Future<void> _fetchVix() async {
    try {
      final data = await _vixService.fetchVixData();
      if (!mounted) return;
      setState(() {
        _vixData = data;
        _error = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = e.toString());
    }
  }

  Future<void> _refreshAll() async {
    await Future.wait([_fetchVix(), _applyRange(_selectedRange)]);
  }

  Future<void> _initializeHistory() async {
    final savedRange = await HistoryRangeStorageService.loadHistoryRange();
    final rangeToApply = savedRange ?? _selectedRange;

    if (!mounted) return;
    await _applyRange(rangeToApply);
  }

  Future<void> _applyRange(ChartRange range) async {
    setState(() {
      _selectedRange = range;
      _isLoadingHistory = true;
      _historyError = null;
    });

    try {
      final points = await _vixHistoryService.fetchHistory(range);
      if (!mounted || _selectedRange != range) return;
      setState(() => _chartPoints = points);
    } catch (e) {
      if (!mounted || _selectedRange != range) return;
      setState(() {
        _chartPoints = [];
        _historyError = e.toString();
      });
    } finally {
      if (mounted && _selectedRange == range) {
        setState(() => _isLoadingHistory = false);
      }
    }

    await HistoryRangeStorageService.saveHistoryRange(range);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: _buildAppBar(),
      body: RefreshIndicator(
        onRefresh: _refreshAll,
        child: SingleChildScrollView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.symmetric(vertical: 16.0),
          child: Column(
            children: [
              _buildFreshnessBanner(),
              _buildVixValue(),
              const SizedBox(height: 32),
              _buildChartSection(),
              const SizedBox(height: 12),
              _buildRangeSelector(),
            ],
          ),
        ),
      ),
    );
  }

  PreferredSizeWidget _buildAppBar() {
    return AppBar(
      title: Text(
        widget.title,
        style: const TextStyle(
          fontSize: 20,
          fontWeight: FontWeight.bold,
        ),
      ),
    );
  }

  /// Warns when the backend reports the value as delayed or stale.
  Widget _buildFreshnessBanner() {
    final data = _vixData;
    if (data == null || _error != null) return const SizedBox.shrink();

    final isStale = data.isStale || data.status == DataStatus.stale;
    final isDelayed = data.status == DataStatus.delayed;
    if (!isStale && !isDelayed) return const SizedBox.shrink();

    final message = isStale
        ? 'Data is out of date. Last update: ${_formatTime(data.lastTradeTime)}'
        : 'Data is delayed. Last update: ${_formatTime(data.lastTradeTime)}';
    final color = isStale ? Colors.red : Colors.orange;

    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(left: 16, right: 16, bottom: 12),
      padding: const EdgeInsets.all(8),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.15),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        children: [
          Icon(Icons.warning_amber, color: color),
          const SizedBox(width: 8),
          Expanded(child: Text(message)),
        ],
      ),
    );
  }

  String _formatTime(DateTime time) {
    final month = time.month.toString().padLeft(2, '0');
    final day = time.day.toString().padLeft(2, '0');
    final hour = time.hour.toString().padLeft(2, '0');
    final minute = time.minute.toString().padLeft(2, '0');
    return '$month-$day $hour:$minute';
  }

  Widget _buildVixValue() {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16.0),
      child: Align(
        alignment: Alignment.topLeft,
        child: _error != null
            ? _buildError()
            : _vixData == null
                ? const CircularProgressIndicator()
                : _buildCurrentVix(),
      ),
    );
  }

  Widget _buildError() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Row(
          children: [
            Icon(Icons.error, color: Colors.red),
            SizedBox(width: 8),
            Expanded(
              child: Text(
                'Could not load VIX data',
                style: TextStyle(color: Colors.red),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        OutlinedButton.icon(
          icon: const Icon(Icons.refresh),
          label: const Text('Retry'),
          onPressed: _fetchVix,
        ),
      ],
    );
  }

  Widget _buildCurrentVix() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text('VIX:'),
        Text(
          _vixData!.currentValue.toStringAsFixed(2),
          style: Theme.of(context).textTheme.headlineMedium,
        ),
      ],
    );
  }

  Widget _buildChartSection() {
    return SizedBox(
      height: 400,
      child: Padding(
        padding: const EdgeInsets.all(16.0),
        child: Listener(
          onPointerDown: (_) =>
              widget.onChartInteractionChanged?.call(true),
          onPointerUp: (_) =>
              widget.onChartInteractionChanged?.call(false),
          onPointerCancel: (_) =>
              widget.onChartInteractionChanged?.call(false),
          child: _buildChart(),
        ),
      ),
    );
  }

  Widget _buildChart() {
    if (_isLoadingHistory && _chartPoints.isEmpty) {
      return const Center(
        child: CircularProgressIndicator(),
      );
    }

    if (_historyError != null && _chartPoints.isEmpty) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text('Could not load history: $_historyError'),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              icon: const Icon(Icons.refresh),
              label: const Text('Retry'),
              onPressed: () => _applyRange(_selectedRange),
            ),
          ],
        ),
      );
    }

    if (_chartPoints.isEmpty) {
      return const Center(
        child: Text('No history data yet'),
      );
    }

    final spots = [
      for (var i = 0; i < _chartPoints.length; i++)
        FlSpot(
          i.toDouble(),
          _chartPoints[i].close,
        ),
    ];

    return LineChart(
      LineChartData(
        gridData: const FlGridData(show: false),
        titlesData: const FlTitlesData(show: false),
        borderData: FlBorderData(show: false),
        lineTouchData: LineTouchData(
          enabled: true,
          touchTooltipData: LineTouchTooltipData(
            getTooltipColor: (_) => AppColors.navyLight,
            getTooltipItems: (touchedSpots) => touchedSpots
                .map(
                  (spot) => LineTooltipItem(
                    spot.y.toStringAsFixed(2),
                    const TextStyle(color: AppColors.offWhite),
                  ),
                )
                .toList(),
          ),
        ),
        lineBarsData: [
          LineChartBarData(
            spots: spots,
            isCurved: true,
            color: AppColors.coral,
            barWidth: 2,
            dotData: const FlDotData(show: false),
            belowBarData: BarAreaData(
              show: true,
              color: Theme.of(context).colorScheme.surfaceContainerLow,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildRangeSelector() {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16.0),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: ChartRange.values.map((range) {
          final isSelected = range == _selectedRange;

          return Expanded(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 2.0),
              child: OutlinedButton(
                onPressed: () => _applyRange(range),
                style: OutlinedButton.styleFrom(
                  padding: const EdgeInsets.symmetric(
                    vertical: 8.0,
                    horizontal: 4.0,
                  ),
                  backgroundColor:
                      isSelected ? AppColors.coral : null,
                  foregroundColor:
                      isSelected ? AppColors.navy : null,
                ),
                child: Text(
                  range.label,
                  style: const TextStyle(fontSize: 16),
                ),
              ),
            ),
          );
        }).toList(),
      ),
    );
  }
}