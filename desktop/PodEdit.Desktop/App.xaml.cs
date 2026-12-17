using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace PodEdit.Desktop;

public partial class App : Application
{
    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        var window = new MainWindow();
        if (e.Args.Contains("--smoke-test", StringComparer.OrdinalIgnoreCase)) {
            if (e.Args.Contains("--light", StringComparer.OrdinalIgnoreCase))
                window.SetLightTheme(true);
            var compact = e.Args.Contains("--compact", StringComparer.OrdinalIgnoreCase);
            var size = compact ? new Size(window.MinWidth, window.MinHeight)
                               : new Size(window.Width, window.Height);
            var content = (FrameworkElement)window.Content;
            content.Measure(size);
            content.Arrange(new Rect(size));
            var worker = Array.IndexOf(e.Args, "--worker-fixture");
            if (worker >= 0 && worker + 1 < e.Args.Length) {
                var fixturePath = e.Args[worker + 1];
                try {
                    var fixture = JsonSerializer.Deserialize<WorkerJob>(File.ReadAllText(fixturePath))
                                  ?? throw new InvalidDataException("Missing smoke-test worker fixture.");
                    await window.ExerciseWorkerAsync(fixture);
                }
                catch (Exception ex) {
                    File.WriteAllText(fixturePath + ".error.log", ex.ToString());
                    Shutdown(1);
                    return;
                }
                window.LogBox.ScrollToEnd();
            }
            await window.WaitForShotFramesAsync();
            content.UpdateLayout();
            var capture = Array.IndexOf(e.Args, "--capture");
            if (capture >= 0 && capture + 1 < e.Args.Length) {
                var bitmap = new RenderTargetBitmap((int)size.Width, (int)size.Height,
                    96, 96, PixelFormats.Pbgra32);
                bitmap.Render(content);
                var encoder = new PngBitmapEncoder();
                encoder.Frames.Add(BitmapFrame.Create(bitmap));
                using var stream = File.Create(e.Args[capture + 1]);
                encoder.Save(stream);
            }
            Shutdown(0);
            return;
        }
        MainWindow = window;
        window.Show();
    }
}
