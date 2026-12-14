import 'dart:async';
import 'package:flutter/material.dart';
import 'package:fl_chart/fl_chart.dart';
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
  });

  final String title;
  final ValueChanged<bool>? onChartInteractionChanged;

  @override
  State<VixHomePage> createState() => _VixHomePageState();
}

class _VixHomePageState extends State<VixHomePage> {
  final VixService _vixService = VixService();
  VixData? _vixData;
  String? _error;
  Timer? _pollTimer;

  final VixHistoryService _vixHistoryService = VixHistoryService();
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
      setState(() {
        _vixData = data;
        _error = null;
      });
    } catch (e) {
      setState(() => _error = e.toString());
    }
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
      body: Padding(
        padding: const EdgeInsets.symmetric(vertical: 16.0),
        child: Column(
          children: [
            _buildVixValue(),
            const SizedBox(height: 32),
            _buildChartSection(),
            const SizedBox(height: 12),
            _buildRangeSelector(),
          ],
        ),
      ),
    );
  }

  PreferredSizeWidget _buildAppBar() {
    return AppBar(
      backgroundColor: Colors.deepPurple,
      title: Text(
        widget.title,
        style: const TextStyle(
          color: Colors.white,
          fontSize: 20,
          fontWeight: FontWeight.bold,
        ),
      ),
    );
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
        child: Text('Could not load history: $_historyError'),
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
            getTooltipColor: (_) =>
                const Color.fromARGB(179, 255, 255, 255),
          ),
        ),
        lineBarsData: [
          LineChartBarData(
            spots: spots,
            isCurved: true,
            color: Colors.deepPurple,
            barWidth: 2,
            dotData: const FlDotData(show: false),
            belowBarData: BarAreaData(
              show: true,
              color: Colors.deepPurple.withValues(alpha: 0.15),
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
                      isSelected ? Colors.deepPurple : null,
                  foregroundColor:
                      isSelected ? Colors.white : null,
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