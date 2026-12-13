import 'dart:async';
import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:flutter_screen_recording/flutter_screen_recording.dart';
import 'package:path_provider/path_provider.dart';
import 'package:path/path.dart' as path;
import 'package:permission_handler/permission_handler.dart';

/// Manages screen + audio recording and saved recording file operations.
class ScreenRecordingService {
  bool _isRecording = false;
  String? _currentRecordingPath;
  DateTime? _recordingStartTime;

  bool get isRecording => _isRecording;
  String? get currentRecordingPath => _currentRecordingPath;
  Duration? get recordingDuration => _recordingStartTime != null
      ? DateTime.now().difference(_recordingStartTime!)
      : null;

  /// Request microphone and storage permissions required for recording.
  Future<bool> requestPermissions() async {
    final micStatus = await Permission.microphone.request();
    if (!micStatus.isGranted) {
      debugPrint('[ScreenRecording] Microphone permission denied');
      return false;
    }

    if (Platform.isAndroid) {
      final storageStatus = await Permission.storage.request();
      if (!storageStatus.isGranted) {
        // Android 11+ requires MANAGE_EXTERNAL_STORAGE when basic storage is denied
        final manageStorage = await Permission.manageExternalStorage.request();
        if (!manageStorage.isGranted) {
          debugPrint('[ScreenRecording] Storage permission denied');
          return false;
        }
      }
    }

    return true;
  }

  /// Start screen recording with audio. Returns true on success.
  Future<bool> startRecording({bool recordAudio = true, String? fileName}) async {
    if (_isRecording) return false;

    try {
      final hasPermissions = await requestPermissions();
      if (!hasPermissions) return false;

      final timestamp = DateTime.now().millisecondsSinceEpoch;
      final name = fileName ?? 'screen_recording_$timestamp';

      final Directory appDir = await getApplicationDocumentsDirectory();
      final String recordingsDir = path.join(appDir.path, 'recordings');
      await Directory(recordingsDir).create(recursive: true);

      _currentRecordingPath = path.join(recordingsDir, '$name.mp4');

      final bool started = await FlutterScreenRecording.startRecordScreenAndAudio(
        name,
        titleNotification: 'Voice Agent Recording',
        messageNotification: 'Recording in progress...',
      );

      if (started) {
        _isRecording = true;
        _recordingStartTime = DateTime.now();
        debugPrint('[ScreenRecording] Recording started: $_currentRecordingPath');
        return true;
      } else {
        debugPrint('[ScreenRecording] Failed to start recording');
        _currentRecordingPath = null;
        return false;
      }
    } catch (e) {
      debugPrint('[ScreenRecording] Error starting recording: $e');
      _isRecording = false;
      _currentRecordingPath = null;
      _recordingStartTime = null;
      return false;
    }
  }

  /// Stop the active recording. Returns the saved file path, or null if none was active.
  Future<String?> stopRecording() async {
    if (!_isRecording) return null;

    try {
      final String? resultPath = await FlutterScreenRecording.stopRecordScreen;

      if (resultPath != null && resultPath.isNotEmpty) {
        _isRecording = false;
        final duration = _recordingStartTime != null
            ? DateTime.now().difference(_recordingStartTime!)
            : Duration.zero;

        debugPrint('[ScreenRecording] Recording stopped: $resultPath (${duration.inSeconds}s)');
        _recordingStartTime = null;

        final File recordedFile = File(resultPath);
        if (await recordedFile.exists() && _currentRecordingPath != null) {
          if (resultPath != _currentRecordingPath) {
            await recordedFile.copy(_currentRecordingPath!);
            await recordedFile.delete();
          }
          final savedPath = _currentRecordingPath;
          _currentRecordingPath = null;
          return savedPath;
        }

        final savedPath = resultPath;
        _currentRecordingPath = null;
        return savedPath;
      } else {
        debugPrint('[ScreenRecording] Stop recording returned null or empty path');
        _isRecording = false;
        _currentRecordingPath = null;
        _recordingStartTime = null;
        return null;
      }
    } catch (e) {
      debugPrint('[ScreenRecording] Error stopping recording: $e');
      _isRecording = false;
      _currentRecordingPath = null;
      _recordingStartTime = null;
      return null;
    }
  }

  /// Return paths of all saved recordings, sorted newest first.
  Future<List<String>> getSavedRecordings() async {
    try {
      final Directory appDir = await getApplicationDocumentsDirectory();
      final String recordingsDir = path.join(appDir.path, 'recordings');
      final Directory dir = Directory(recordingsDir);

      if (!await dir.exists()) return [];

      final List<String> recordings = dir
          .listSync()
          .where((f) => f is File && (f.path.endsWith('.mp4') || f.path.endsWith('.mov')))
          .map((f) => f.path)
          .toList();

      recordings.sort((a, b) =>
          File(b).lastModifiedSync().compareTo(File(a).lastModifiedSync()));

      return recordings;
    } catch (e) {
      debugPrint('[ScreenRecording] Error getting saved recordings: $e');
      return [];
    }
  }

  Future<bool> deleteRecording(String filePath) async {
    try {
      final File file = File(filePath);
      if (await file.exists()) {
        await file.delete();
        return true;
      }
      return false;
    } catch (e) {
      debugPrint('[ScreenRecording] Error deleting recording: $e');
      return false;
    }
  }

  Future<int> deleteAllRecordings() async {
    try {
      final recordings = await getSavedRecordings();
      int deleted = 0;
      for (final r in recordings) {
        if (await deleteRecording(r)) deleted++;
      }
      return deleted;
    } catch (e) {
      debugPrint('[ScreenRecording] Error deleting all recordings: $e');
      return 0;
    }
  }

  Future<int> getRecordingSize(String filePath) async {
    try {
      final File file = File(filePath);
      return await file.exists() ? await file.length() : 0;
    } catch (_) {
      return 0;
    }
  }

  static String formatFileSize(int bytes) {
    if (bytes < 1024) return '$bytes B';
    if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
    if (bytes < 1024 * 1024 * 1024) return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
    return '${(bytes / (1024 * 1024 * 1024)).toStringAsFixed(1)} GB';
  }

  void dispose() {
    if (_isRecording) stopRecording();
  }
}
