using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace PodEdit.Desktop;

public partial class MainWindow
{
    private readonly CancellationTokenSource?[] _monitorRequests = new CancellationTokenSource?[2];
    private string? _reviewPath;
    private Shot[] _shots = [];
    private double? _reviewOffset;
    private Task _seekTask = Task.CompletedTask;
    internal Task WaitForShotFramesAsync() => _seekTask;
    private static readonly Brush[] AngleBrushes = {
        new SolidColorBrush(Color.FromRgb(255, 195, 103)),
        new SolidColorBrush(Color.FromRgb(88, 211, 202))
    };

    private static string? LocalFfmpegDirectory()
    {
        var root = FindProjectRoot();
        if (root is null) return null;
        var bin = Path.Combine(root.FullName, "tmp", "audit-tools", "bin");
        return File.Exists(Path.Combine(bin, "ffmpeg.exe")) ? bin : null;
    }

    private async Task UpdateMonitorAsync(int index, string path, double seconds = 0)
    {
        _monitorRequests[index]?.Cancel();
        using var request = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        _monitorRequests[index] = request;
        var view = index == 0 ? Monitor1 : Monitor2;
        var hint = index == 0 ? MonitorHint1 : MonitorHint2;
        view.Source = null;
        ((FrameworkElement)hint.Parent).Visibility = Visibility.Visible;
        hint.Text = $"Drop Camera {index + 1} here";
        try {
            if (seconds < 0) { hint.Text = "Camera had not started"; return; }
            if (!File.Exists(path) || !VideoExtensions.Contains(Path.GetExtension(path))) return;
            hint.Text = "Reading source…";
            await Task.Delay(180, request.Token);
            var bin = LocalFfmpegDirectory();
            var start = new ProcessStartInfo(bin is null ? "ffmpeg.exe" : Path.Combine(bin, "ffmpeg.exe")) {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true,
                RedirectStandardError = true
            };
            foreach (var arg in new[] { "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
                        "-ss", seconds.ToString("F9", CultureInfo.InvariantCulture),
                        "-i", Path.GetFullPath(path), "-map", "0:v:0", "-frames:v", "1", "-vf",
                        "scale=480:270:force_original_aspect_ratio=decrease", "-c:v", "mjpeg",
                        "-f", "image2pipe", "pipe:1" })
                start.ArgumentList.Add(arg);
            using var process = Process.Start(start);
            if (process is null) return;
            using var cancel = request.Token.Register(() => {
                try { if (!process.HasExited) process.Kill(); } catch (InvalidOperationException) { }
            });
            using var memory = new MemoryStream();
            await Task.WhenAll(process.StandardOutput.BaseStream.CopyToAsync(memory, request.Token),
                               process.StandardError.ReadToEndAsync(request.Token),
                               process.WaitForExitAsync(request.Token));
            request.Token.ThrowIfCancellationRequested();
            if (process.ExitCode != 0 || memory.Length == 0) {
                hint.Text = "Frame unavailable";
                return;
            }
            memory.Position = 0;
            var frame = new BitmapImage();
            frame.BeginInit();
            frame.CacheOption = BitmapCacheOption.OnLoad;
            frame.StreamSource = memory;
            frame.EndInit();
            frame.Freeze();
            view.Source = frame;
            ((FrameworkElement)hint.Parent).Visibility = Visibility.Collapsed;
            hint.Text = "";
        }
        catch (Exception ex) when (ex is OperationCanceledException or IOException or
                    System.ComponentModel.Win32Exception or NotSupportedException or FormatException) {
            if (_monitorRequests[index] == request) hint.Text = "Frame unavailable";
        }
        finally {
            if (_monitorRequests[index] == request) _monitorRequests[index] = null;
        }
    }

    private void ToggleLog_Click(object sender, RoutedEventArgs e) =>
        DisplayLog(LogBox.Visibility != Visibility.Visible);

    private void DisplayLog(bool visible)
    {
        LogBox.Visibility = visible ? Visibility.Visible : Visibility.Collapsed;
        SequencePane.Visibility = !visible && _shots.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        EmptyTimeline.Visibility = !visible && _shots.Length == 0 ? Visibility.Visible : Visibility.Collapsed;
        WorkspaceTitle.Text = visible ? "Processing log" : "Edit timeline";
        LogToggle.Content = visible ? "Edit timeline" : "Processing log";
        if (visible) LogBox.ScrollToEnd();
    }

    private void ClearSequence()
    {
        foreach (var track in new[] { TrackA, TrackB }) {
            track.Children.Clear();
            track.ColumnDefinitions.Clear();
        }
        CutList.Items.Clear();
        Ruler.Children.Clear();
        Screen1.BorderBrush = Screen2.BorderBrush = Brushes.Transparent;
        PreviousShot.IsEnabled = NextShot.IsEnabled = false;
        _shots = [];
        _reviewOffset = null;
        Playhead.Visibility = Visibility.Hidden;
        MonitorPosition.Text = "";
        AngleLabelA.Text = "A   MASTER";
        AngleLabelB.Text = "B   ANGLE";
        PlayPreviewButton.ToolTip = null;
        SequenceInfo.Text = "Select a shot to compare both angles.";
        DisplayLog(LogBox.Visibility == Visibility.Visible);
        ReviewButton.IsEnabled = false;
        _reviewPath = null;
        _timelinePath = null;
        _previewPath = null;
        _outputPath = null;
        ShowTimelineButton.IsEnabled = PlayPreviewButton.IsEnabled = OpenOutputButton.IsEnabled = false;
    }

    private sealed record Shot(int camera, double start, double duration);
    private sealed record ShotRow(string Number, string Start, string Angle, string Length);

    private void ShowSequence(string? path, string? manifest)
    {
        if (!File.Exists(path)) return;
        try {
            var shots = JsonSerializer.Deserialize<Shot[]>(File.ReadAllText(path));
            if (shots is null || shots.Length == 0 || shots.Any(s => s.camera is < 1 or > 2 ||
                !double.IsFinite(s.duration) || s.duration <= 0 || !double.IsFinite(s.start))) return;
            var end = TimeSpan.FromSeconds(shots[^1].start + shots[^1].duration);
            _shots = shots;
            SequenceInfo.Text = $"{shots.Length} shots    /    {shots.Length - 1} cuts    /    {end:hh\\:mm\\:ss}";
            for (int i = 0; i < shots.Length; i++) {
                var shot = shots[i];
                var angle = shot.camera == 1 ? "A" : "B";
                var time = TimeSpan.FromSeconds(shot.start);
                string label = string.Format(CultureInfo.InvariantCulture,
                    "{0:00}    {1:hh\\:mm\\:ss\\.fff}    Camera {2}    {3:0.00} s", i + 1, time, angle, shot.duration);
                foreach (var track in new[] { TrackA, TrackB })
                    track.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(shot.duration, GridUnitType.Star) });
                var bar = new Border { Background = AngleBrushes[shot.camera - 1], ToolTip = label,
                                       Cursor = System.Windows.Input.Cursors.Hand };
                var shotIndex = i;
                bar.MouseLeftButtonUp += (_, _) => {
                    CutList.SelectedIndex = shotIndex;
                    CutList.ScrollIntoView(CutList.SelectedItem);
                };
                Grid.SetColumn(bar, i);
                (shot.camera == 1 ? TrackA : TrackB).Children.Add(bar);
                CutList.Items.Add(new ShotRow((i + 1).ToString("00"), time.ToString(@"hh\:mm\:ss\.fff"),
                    $"Cam {angle}", shot.duration.ToString("0.00", CultureInfo.InvariantCulture) + " s"));
            }
            DisplayLog(false);
            if (File.Exists(manifest)) {
                using var doc = JsonDocument.Parse(File.ReadAllText(manifest));
                var root = doc.RootElement;
                if (root.TryGetProperty("sync", out var sync) && sync.TryGetProperty("offset_seconds", out var offset) &&
                    root.TryGetProperty("configuration", out var config) && config.TryGetProperty("timeline_fps", out var rate)
                    && rate.TryGetDouble(out var fps) && fps > 0 && offset.TryGetDouble(out var delta))
                    _reviewOffset = Math.Round(delta * fps) / fps;
            }
            DrawRuler();
            CutList.SelectedIndex = 0;
        } catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException or OverflowException) {
            LogBox.AppendText($"Could not read shot list: {ex.Message}{Environment.NewLine}");
        }
    }

    private void SelectShot(object sender, SelectionChangedEventArgs e)
    {
        int index = CutList.SelectedIndex;
        PreviousShot.IsEnabled = index > 0;
        NextShot.IsEnabled = index >= 0 && index + 1 < _shots.Length;
        if (index < 0 || index >= _shots.Length) return;
        Screen1.BorderBrush = _shots[index].camera == 1 ? AngleBrushes[0] : Brushes.Transparent;
        Screen2.BorderBrush = _shots[index].camera == 2 ? AngleBrushes[1] : Brushes.Transparent;
        var shot = _shots[index];
        PositionPlayhead();
        var time = TimeSpan.FromSeconds(shot.start);
        AngleLabelA.Text = shot.camera == 1 ? "A   ON TIMELINE" : "A   MASTER";
        AngleLabelB.Text = shot.camera == 2 ? "B   ON TIMELINE" : "B   ANGLE";
        MonitorPosition.Text = $"Shot {index + 1}    {time:hh\\:mm\\:ss\\.fff}";
        if (_reviewOffset is not { } offset) return;
        _seekTask = Task.WhenAll(UpdateMonitorAsync(0, Camera1Box.Text, shot.start),
                                 UpdateMonitorAsync(1, Camera2Box.Text, shot.start - offset));
    }

    private void PathBlur(object sender, RoutedEventArgs e)
    {
        var field = (TextBox)sender;
        field.Dispatcher.InvokeAsync(() => {
            if (!field.IsKeyboardFocusWithin) field.ScrollToHorizontalOffset(field.ExtentWidth);
        }, System.Windows.Threading.DispatcherPriority.Background);
    }

    private void StepShot(object sender, RoutedEventArgs e)
    {
        int target = CutList.SelectedIndex + (sender == NextShot ? 1 : -1);
        if (target < 0 || target >= _shots.Length) return;
        DisplayLog(false);
        CutList.SelectedIndex = target;
        CutList.ScrollIntoView(CutList.SelectedItem);
    }

    private void TimelineResized(object sender, SizeChangedEventArgs e)
    {
        PositionPlayhead();
        DrawRuler();
    }

    private void DrawRuler()
    {
        Ruler.Children.Clear();
        if (_shots.Length == 0 || Ruler.ActualWidth < 100) return;
        var length = _shots[^1].start + _shots[^1].duration;
        int divisions = Math.Max(2, (int)(Ruler.ActualWidth / 110));
        for (int i = 0; i <= divisions; ++i) {
            var time = TimeSpan.FromSeconds(length * i / divisions);
            var mark = new TextBlock { Text = time.ToString(length >= 3600 ? @"hh\:mm\:ss" : @"mm\:ss"),
                FontSize = 11, FontFamily = new FontFamily("Consolas") };
            mark.SetResourceReference(TextBlock.ForegroundProperty, "MutedBrush");
            mark.Measure(new Size(double.PositiveInfinity, 20));
            Canvas.SetLeft(mark, Math.Clamp(Ruler.ActualWidth * i / divisions - mark.DesiredSize.Width / 2,
                0, Ruler.ActualWidth - mark.DesiredSize.Width));
            Ruler.Children.Add(mark);
        }
    }

    private void PositionPlayhead()
    {
        int index = CutList.SelectedIndex;
        if (index < 0 || index >= _shots.Length) return;
        var duration = _shots[^1].start + _shots[^1].duration;
        Canvas.SetLeft(Playhead, PlayheadLayer.ActualWidth * _shots[index].start / duration);
        Playhead.Visibility = Visibility.Visible;
    }

    private void MonitorDrop(object sender, DragEventArgs e)
    {
        if (!EditableSetup.IsEnabled || e.Data.GetData(DataFormats.FileDrop) is not string[] files ||
            files.Length != 1 || !File.Exists(files[0]) || !VideoExtensions.Contains(Path.GetExtension(files[0]))) return;
        var box = ((FrameworkElement)sender).Tag?.ToString() == "2" ? Camera2Box : Camera1Box;
        box.Text = files[0];
        e.Handled = true;
    }

    private void Review_Click(object sender, RoutedEventArgs e) => OpenFile(_reviewPath);

    private void OpenEdit_Click(object sender, RoutedEventArgs e)
    {
        var dialog = new Microsoft.Win32.OpenFileDialog {
            Title = "Open a completed edit", Filter = "PodEdit run manifest|run_manifest.json",
            CheckFileExists = true
        };
        if (dialog.ShowDialog(this) != true) return;
        try { OpenSavedEdit(dialog.FileName); }
        catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException or
               KeyNotFoundException or ArgumentException or UnauthorizedAccessException) {
            MessageBox.Show(this, ex.Message, "Cannot open this edit", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    internal void OpenSavedEdit(string manifest)
    {
        var folder = Path.GetDirectoryName(Path.GetFullPath(manifest))!;
        using var doc = JsonDocument.Parse(File.ReadAllText(manifest));
        var root = doc.RootElement;
        var inputs = root.GetProperty("inputs");
        var outputs = root.GetProperty("outputs");
        string? Artifact(string key, string extension) {
            if (!outputs.TryGetProperty(key, out var entry) || entry.ValueKind != JsonValueKind.String)
                return null;
            var name = Path.GetFileName(entry.GetString());
            if (string.IsNullOrEmpty(name) || !string.Equals(Path.GetExtension(name), extension,
                    StringComparison.OrdinalIgnoreCase)) return null;
            var path = Path.Combine(folder, name);
            return File.Exists(path) ? path : null;
        }
        var segments = Artifact("segments", ".json");
        var xml = Artifact("xml", ".xml");
        if (segments is null || xml is null) throw new InvalidDataException("The shot list or timeline XML is missing from this folder.");
        var a = inputs.GetProperty("camera1").GetProperty("path").GetString();
        var b = inputs.GetProperty("camera2").GetProperty("path").GetString();
        if (a is null || b is null) throw new InvalidDataException("The manifest does not identify both cameras.");
        ClearSequence();
        Camera1Box.Text = a;
        Camera2Box.Text = b;
        // A new edit must not silently overwrite the run just opened for review.
        if (string.IsNullOrWhiteSpace(OutputBox.Text) || string.Equals(OutputBox.Text, folder, StringComparison.OrdinalIgnoreCase))
            OutputBox.Text = Path.Combine(Path.GetDirectoryName(folder) ?? folder, $"edit-{DateTime.Now:yyyyMMdd-HHmmss}");
        _timelinePath = xml;
        _previewPath = Artifact("preview", ".mp4");
        _reviewPath = Artifact("switch_review", ".mp4");
        _outputPath = folder;
        OpenOutputButton.IsEnabled = ShowTimelineButton.IsEnabled = true;
        PlayPreviewButton.IsEnabled = _previewPath is not null;
        ReviewButton.IsEnabled = _reviewPath is not null;
        Progress.Value = 1;
        TimingText.Text = "";
        LogBox.Clear();
        var needsReview = root.TryGetProperty("cut_report_summary", out var report)
            && report.TryGetProperty("mapping_status", out var status)
            && status.GetString()?.StartsWith("fallback", StringComparison.OrdinalIgnoreCase) == true;
        StatusText.Text = needsReview ? "Saved edit — review camera assignments" : "Saved edit";
        ShowSequence(segments, manifest);
    }
}
