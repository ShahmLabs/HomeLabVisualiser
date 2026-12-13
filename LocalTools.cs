using System;
using System.Drawing;
using System.Text;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

partial class Dashboard {
    void LocalTool(string view,string id="") {
        string title=view=="map"?"Topology map":view=="brief"?"AI brief":view=="compose"?"Bulk editor":
            view=="environment"?"Environment comparison":"Operations";
        using(var tool=new Form { Text=title+" · Homelab Visualizer",ShowInTaskbar=false,Icon=Icon,
            StartPosition=FormStartPosition.CenterParent,ClientSize=ClientSize,MinimumSize=MinimumSize,
            BackColor=Paper,Font=TextFont }) {
            var message=Caption("Loading "+title+"…",Section,Hint);
            message.Dock=DockStyle.Fill; message.TextAlign=ContentAlignment.MiddleCenter;
            tool.Controls.Add(message);
            tool.Shown+=async delegate {
                try {
                    Session();
                    string origin="http://127.0.0.1:"+port+"/";
                    string token=authorization;
                    var panel=new WebView2 { Dock=DockStyle.Fill,AllowExternalDrop=false,
                        CreationProperties=new CoreWebView2CreationProperties {
                            UserDataFolder=System.IO.Path.Combine(DataFolder,"LocalTools"),
                            IsInPrivateModeEnabled=true,
                            AdditionalBrowserArguments="--disable-background-networking --disable-sync --disable-gpu"
                        }
                    };
                    tool.Controls.Add(panel);
                    await panel.EnsureCoreWebView2Async();
                    if(tool.IsDisposed || !tool.Visible) return;
                    var core=panel.CoreWebView2;
                    var prefs=core.Settings;
                    prefs.AreDefaultContextMenusEnabled=false;
                    prefs.AreDevToolsEnabled=false;
                    prefs.AreBrowserAcceleratorKeysEnabled=false;
                    prefs.IsGeneralAutofillEnabled=false;
                    prefs.IsPasswordAutosaveEnabled=false;
                    prefs.AreHostObjectsAllowed=false;
                    prefs.IsWebMessageEnabled=false;
                    prefs.IsStatusBarEnabled=false;
                    core.NewWindowRequested+=delegate(object s,CoreWebView2NewWindowRequestedEventArgs e) { e.Handled=true; };
                    core.LaunchingExternalUriScheme+=delegate(object s,CoreWebView2LaunchingExternalUriSchemeEventArgs e) { e.Cancel=true; };
                    core.FrameNavigationStarting+=delegate(object s,CoreWebView2NavigationStartingEventArgs e) { e.Cancel=true; };
                    core.NavigationStarting+=delegate(object s,CoreWebView2NavigationStartingEventArgs e) {
                        e.Cancel=e.Uri!=origin && !e.Uri.StartsWith(origin+"#",StringComparison.Ordinal);
                        if(e.Uri==origin+"return") tool.BeginInvoke(new Action(tool.Close));
                    };
                    core.AddWebResourceRequestedFilter("*",CoreWebView2WebResourceContext.All,CoreWebView2WebResourceRequestSourceKinds.All);
                    core.WebResourceRequested+=delegate(object s,CoreWebView2WebResourceRequestedEventArgs e) {
                        string uri=e.Request.Uri;
                        if(uri.StartsWith(origin+"api/",StringComparison.Ordinal)) {
                            e.Request.Headers.SetHeader("Authorization","Bearer "+token);
                        } else if(!uri.StartsWith(origin,StringComparison.Ordinal)) {
                            e.Response=core.Environment.CreateWebResourceResponse(null,403,"Local only","");
                        }
                    };
                    core.NavigationCompleted+=delegate(object s,CoreWebView2NavigationCompletedEventArgs e) {
                        if(e.IsSuccess) { panel.BringToFront(); panel.Focus(); }
                        else message.Text="Local view unavailable. Close this window and refresh the dashboard.";
                    };
                    core.Navigate(origin+"#|"+view+"|"+Convert.ToBase64String(Encoding.UTF8.GetBytes(id)));
                } catch(Exception) {
                    if(!tool.IsDisposed) message.Text="Cannot load "+title+". Check the local collector and Windows WebView2 runtime.";
                }
            };
            tool.ShowDialog(this);
        }
    }
}
