using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Text;
using System.IO;
using System.Linq;
using System.Windows.Data;
using System.ComponentModel;
using System.Collections.Generic;
using System.Diagnostics;
using System.Web.Script.Serialization;
using System.Windows.Input;
using System.Text.RegularExpressions;
using System.Runtime.InteropServices;
[assembly: System.Reflection.AssemblyTitle("Yuzuha-crawl")]
[assembly: System.Reflection.AssemblyVersion("1.2.0.0")]
[assembly: System.Reflection.AssemblyProduct("Yuzuha-crawl")]
class Row {
 public string Url{get;set;} public string Site{get;set;} public string Title{get;set;} public string Status{get;set;} public string Date{get;set;}
 public long? Views{get;set;} public long? Likes{get;set;}
 public string Plays{get{return Views.HasValue?Views.Value.ToString("N0"):"—";}}
 public string Hearts{get{return Likes.HasValue?Likes.Value.ToString("N0"):"—";}}
 public string ActionLabel{get{return Desktop.excludedView?"恢复":"排除";}} bool pick=true;
 public bool Pick{get{return pick;}set{pick=value;Desktop.Count();}}
}
class EventInfo {
 public string msg,url,title,status,date,script,prompt,notice;
 public long? views,likes;
 public bool done;
}
partial class Desktop{
 internal static bool excludedView;
 static string exclusionFile="excluded.json";
 static string[] terms=new string[0];
 static bool Valid(string url){
 Uri u;
 return Uri.TryCreate(url,UriKind.Absolute,out u)&&u.Scheme=="https"&&u.IsDefaultPort&&u.UserInfo==""&&Regex.IsMatch(u.Host,@"^(?:(?:www\.|m\.|vm\.|vt\.)?tiktok\.com|(?:www\.)?instagram\.com)$");
 }
 static string VideoKey(Row r){
 var m=Regex.Match(r.Url,@"/video/(\d+)/?$");
 return m.Success?"tk:"+m.Groups[1].Value:r.Url;
 }
 static HashSet<string> excluded=new HashSet<string>();
 static void LoadExcluded(){
 if(!File.Exists(exclusionFile))return;
 try{
 foreach(var saved in json.Deserialize<Row[]>(File.ReadAllText(exclusionFile))){
 if(saved==null||!Valid(saved.Url)||!excluded.Add(VideoKey(saved)))continue;
 saved.Status="已排除";saved.Pick=false;data.Add(saved);
 }
 }catch{Note("无法读取排除记录，请检查 excluded.json。");}
 }
 static bool changing;
 static void Change(IEnumerable<Row> rows){
 if(busy){Note("当前任务完成后可修改排除列表。");return;}
 var picked=rows.ToList();
 if(picked.Count==0){Note("请先勾选视频，或点每行右侧的按钮。");return;}
 var next=new HashSet<string>(excluded);
 foreach(var r in picked){if(excludedView)next.Remove(VideoKey(r));else next.Add(VideoKey(r));}
 try{
 var tmp=exclusionFile+".tmp";
 File.WriteAllText(tmp,json.Serialize(data.Where(r=>next.Contains(VideoKey(r))).Select(r=>new{r.Url,r.Site,r.Title,r.Date,r.Views,r.Likes}).ToArray()));
 if(File.Exists(exclusionFile))File.Replace(tmp,exclusionFile,null);else File.Move(tmp,exclusionFile);
 }catch{Note("无法保存排除记录，列表未修改。");return;}
 changing=true;
 foreach(var r in data.Where(r=>excluded.Contains(VideoKey(r))!=next.Contains(VideoKey(r)))){
 r.Pick=false;if(r.Status=="已排除")r.Status="待分析";
 }
 changing=false;excluded=next;Update();Note(excludedView?"已恢复到候选列表，默认不勾选。":"已排除 "+picked.Count+" 条，点击「已排除」可恢复。");
 }
 static void Rules(){
 if(busy||excludedView)return;
 var pool=data.Where(r=>!excluded.Contains(VideoKey(r))).ToList();
 if(pool.Count==0){Note("请先导入视频并分析数据。");return;}
 var dialog=(Window)XamlReader.Parse(File.ReadAllText("Rules.xaml"));
 dialog.Owner=w;dialog.Icon=w.Icon;dialog.Background=w.Background;
 foreach(var type in new[]{typeof(Button),typeof(TextBox)})dialog.Resources[type]=w.Resources[type];
 var boxes=new[]{"Plays","Hearts","Rate"}.Select(id=>(TextBox)dialog.FindName(id)).ToArray();
 var before=(DatePicker)dialog.FindName("Before");
 var all=(RadioButton)dialog.FindName("Every");
 var scope=(ComboBox)dialog.FindName("Scope");
 var preview=(TextBlock)dialog.FindName("Preview");
 var apply=(Button)dialog.FindName("Apply");
 if(Min("Views")>0)boxes[0].Text=Min("Views").ToString();
 if(Min("Likes")>0)boxes[1].Text=Min("Likes").ToString();
 var matches=new List<Row>();
 Action refresh=()=>{
 matches.Clear();apply.IsEnabled=false;apply.Content="确认排除";
 var rules=new List<Func<Row,bool?>>();
 for(int j=0;j<3;j++){
 string raw=boxes[j].Text.Trim();if(raw=="")continue;
 int i=j;decimal n;
 bool wan=i<2&&raw.EndsWith("万");
 if(wan)raw=raw.Substring(0,raw.Length-1);
 if(i==2)raw=raw.TrimEnd('%','％');
 if(!decimal.TryParse(raw,System.Globalization.NumberStyles.AllowDecimalPoint,System.Globalization.CultureInfo.InvariantCulture,out n)||n<0||n>long.MaxValue){
 preview.Text="请填写有效数字，例如 100000、10万 或 2.5%。";return;}
 if(wan)n*=10000;
 if(i<2&&decimal.Truncate(n)!=n){preview.Text="播放量和点赞量须为整数。";return;}
 if(i==0)rules.Add(r=>r.Views.HasValue?(bool?)(r.Views.Value<n):null);
 if(i==1)rules.Add(r=>r.Likes.HasValue?(bool?)(r.Likes.Value<n):null);
 if(i==2)rules.Add(r=>r.Views>0&&r.Likes.HasValue?(bool?)(100m*r.Likes.Value/r.Views.Value<n):null);
 }
 if(before.SelectedDate.HasValue){
 var day=before.SelectedDate.Value;
 rules.Add(r=>{DateTime d;return DateTime.TryParseExact(r.Date,"yyyy-MM-dd",System.Globalization.CultureInfo.InvariantCulture,System.Globalization.DateTimeStyles.None,out d)?(bool?)(d<day):null;});
 }
 if(rules.Count==0){preview.Text="填写至少一个条件，留空的条件不参与筛选。";return;}
 var source=scope.SelectedIndex==1?Visible().ToList():scope.SelectedIndex==2?Visible().Where(r=>r.Pick).ToList():pool;
 int unknown=0;
 foreach(var r in source){
 var flags=rules.Select(f=>f(r)).ToArray();
 if(flags.Any(x=>!x.HasValue)){unknown++;continue;}
 if(all.IsChecked==true?flags.All(x=>x==true):flags.Any(x=>x==true))matches.Add(r);
 }
 preview.Text=String.Format("范围 {0} 条   ·   排除 {1} 条   ·   保留 {2} 条\n其中 {3} 条数据不足，已保留。",source.Count,matches.Count,source.Count-matches.Count,unknown);
 apply.Content="确认排除 "+matches.Count+" 条";apply.IsEnabled=matches.Count>0;
 };
 foreach(var box in boxes)box.TextChanged+=(s,e)=>refresh();
 before.SelectedDateChanged+=(s,e)=>refresh();scope.SelectionChanged+=(s,e)=>refresh();
 all.Checked+=(s,e)=>refresh();all.Unchecked+=(s,e)=>refresh();
 apply.Click+=(s,e)=>{refresh();if(matches.Count>0)dialog.DialogResult=true;};
 refresh();if(dialog.ShowDialog()==true)Change(matches);
 }
 static void OpenPost(Row r){
 if(r==null||!Valid(r.Url)){Note("无法识别原帖链接。");return;}
 try{
 var exe=new[]{"ProgramFiles","ProgramFiles(x86)","LocalAppData"}.Select(Environment.GetEnvironmentVariable).Where(x=>!String.IsNullOrEmpty(x)).Select(x=>Path.Combine(x,@"Google\Chrome\Application\chrome.exe")).FirstOrDefault(File.Exists);
 if(exe!=null){Process.Start(new ProcessStartInfo(exe,"\""+new Uri(r.Url).AbsoluteUri+"\""){UseShellExecute=false});return;}
 }catch{}
 try{Process.Start(new ProcessStartInfo(r.Url){UseShellExecute=true});}
 catch{Note("浏览器无法启动。可右键视频复制原帖链接。");}
 }
 static Window w; static Process worker; static bool test,busy; static int phase;
 static string site="tk"; static DataGrid grid; static List<Row> data=new List<Row>();
 static ListCollectionView view; static JavaScriptSerializer json=new JavaScriptSerializer{MaxJsonLength=67108864};
 static T Find<T>(string id){return (T)w.FindName(id);}
 static Button B(string id){return Find<Button>(id);}
 static TextBox T(string id){return Find<TextBox>(id);}
 static TextBlock L(string id){return Find<TextBlock>(id);}
 static void Note(string msg){L("Status").Text=msg;if(test) File.AppendAllText("checks/report.txt",msg+Environment.NewLine);}
 static long Min(string id){long n;return long.TryParse(T(id).Text,out n)?Math.Max(0,n):0;}
 static IEnumerable<Row> Visible(){return view.Cast<Row>();}
 public static void Count(){
 if(view==null||changing)return;
 B("Rules").IsEnabled=!busy&&!excludedView;
 int n=view.Count,k=Visible().Count(x=>x.Pick);
 L("Count").Text=String.Format("{0}   ·   显示 {1} 条   ·   已选 {2} 条",excludedView?"已排除":"候选 "+(data.Count-excluded.Count)+" 条",n,k);
 B("Excluded").Content=excludedView?"返回候选":"已排除 ("+excluded.Count+")";
 B("MoveRows").Content=excludedView?"恢复所选":"排除所选";
 B("Read").IsEnabled=B("Save").IsEnabled=!busy&&!excludedView;
 Find<CheckBox>("All").IsChecked=n>0&&k==n;
 Find<StackPanel>("Empty").Visibility=n==0?Visibility.Visible:Visibility.Hidden;
 L("Help").Text=excludedView?"暂无排除记录":data.Count==excluded.Count?"搜索或导入视频，也可以从已排除列表恢复":"当前没有符合条件的视频，可重置筛选";
 }
 static void Update(){view.Refresh();Count();}
 static void Lock(bool b){busy=b;foreach(var id in new[]{"Search","Login","Read","Save","Import","Story","MoveRows","Excluded"})B(id).IsEnabled=!b;Count();}
 static void Send(string op,string text,string[] urls){
 if(busy)return;
 try{
 Lock(true); Note(op=="search"?"正在搜索，请稍候…":"正在处理…");
 var bytes=Encoding.UTF8.GetBytes(json.Serialize(new{op=op,text=text,site=site,urls=urls})+"\n");
 worker.StandardInput.BaseStream.Write(bytes,0,bytes.Length);worker.StandardInput.BaseStream.Flush();
 }catch{Lock(false);Note("后台服务不可用，请重新启动软件。");}
 }
 static void Batch(string op){
 if(excludedView)return;
 var urls=Visible().Where(r=>r.Pick&&!excluded.Contains(VideoKey(r))).Select(r=>r.Url).ToArray();
 if(urls.Length==0){Note("请先勾选要处理的可见视频。");return;}
 if(op=="save"&&!test&&MessageBox.Show(w,"确认有权保存这 "+urls.Length+" 条视频到本地？","下载视频",MessageBoxButton.OKCancel)!=MessageBoxResult.OK)return;
 Send(op,"",urls);
 }
 static void OnLine(string line){
 if(line==null){if(ai!=null){StoryLock(false);Message("后台停止，请重启。");}if(w.IsVisible)Note("后台已停止，请重新打开程序。");return;}
 EventInfo e;try{e=json.Deserialize<EventInfo>(line);}catch{return;}
 if(e==null)return;
 if(ai!=null&&ai.IsVisible){if(e.notice!=null)Message(e.notice);if(e.script!=null){Field<TextBox>("Result").Text=e.script;generated=e.prompt;}if(e.done)StoryLock(false);} if(e.msg!=null)Note(e.msg);
 if(e.url!=null){
 if(!Valid(e.url))return;
 var key=VideoKey(new Row{Url=e.url});var r=data.Find(x=>x.Url==e.url||VideoKey(x)==key);
 if(r==null){r=new Row{Url=e.url,Site=e.url.Contains("tiktok.com/")?"TikTok":"Instagram",Title=e.url,Date="—"};data.Add(r);}
 else if(e.status=="待分析")return;
 if(!String.IsNullOrWhiteSpace(e.title))r.Title=e.title.Replace("\n"," ").Replace("\r","");
 if(e.date!=null&&e.date.Length==8)r.Date=e.date.Insert(6,"-").Insert(4,"-");
 r.Views=e.views??r.Views;r.Likes=e.likes??r.Likes;r.Status=e.status;Update();
 }
 if(e.done){Lock(false);if(test){
 if(phase++==0)Batch("read");else if(phase==2){B("Hot").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));Note("筛选后 "+view.Count);B("Reset").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));Batch("save");}
 else {foreach(var r in data)File.AppendAllText("checks/report.txt",r.Site+" "+r.Plays+" "+r.Hearts+" "+r.Status+Environment.NewLine);Snapshot();w.Close();}
 }}
 }
 static void Snapshot(){
 w.UpdateLayout();var bmp=new RenderTargetBitmap((int)w.ActualWidth,(int)((FrameworkElement)w.Content).ActualHeight+39,96,96,PixelFormats.Pbgra32);bmp.Render(w);
 var enc=new PngBitmapEncoder();enc.Frames.Add(BitmapFrame.Create(bmp));using(var f=File.Create("checks/window.png"))enc.Save(f);
 }
 static void Platform(string s){
 StopWatching();
 B("Search").Content=s=="tk"?"Chrome 搜索 ↗":"搜索视频";
 B("Search").ToolTip=s=="tk"?"打开普通 Chrome。复制结果后切回软件，5 分钟内自动导入一次 TikTok 链接。":"按话题搜索";
 site=s;foreach(var id in new[]{"TK","IG"}){
 bool active=id.ToLower()==s;B(id).Background=active?(Brush)w.Resources["action"]:new SolidColorBrush(Color.FromRgb(235,241,248));B(id).Foreground=active?Brushes.White:Brushes.DarkSlateGray;}
 L("Hint").Text=s=="tk"?"输入 TikTok 关键词，例如 travel":"输入 Instagram 话题，例如 travel";
 }
 [DllImport("user32.dll")] static extern uint GetClipboardSequenceNumber();
 static uint sequence;
 static DateTime until;
 static void StopWatching(){until=DateTime.MinValue;}
 internal static string Links(string html,string plain){
 var links=new Dictionary<string,string>();
 Action<string> add=raw=>{
 Uri u;
 if(raw.StartsWith("/@"))raw="https://www.tiktok.com"+raw;
 if(!Uri.TryCreate(raw,UriKind.Absolute,out u)||u.Scheme!="https"||!Regex.IsMatch(u.Host,@"^(?:www\.|m\.)?tiktok\.com$"))return;
 var m=Regex.Match(u.AbsolutePath,@"^/@[\w.-]+/video/(\d+)/?$");
 if(m.Success&&!links.ContainsKey(m.Groups[1].Value))links.Add(m.Groups[1].Value,"https://www.tiktok.com"+u.AbsolutePath.TrimEnd('/'));
 };
 if(html.Length<16000000){
 foreach(Match a in Regex.Matches(html,@"<a\s[^<>]*?\bhref\s*=\s*[""']([^""']+)[""']",RegexOptions.IgnoreCase,TimeSpan.FromSeconds(1)))add(System.Net.WebUtility.HtmlDecode(a.Groups[1].Value));
 }
 foreach(string s in plain.Split(new[]{'\n','\r'},StringSplitOptions.RemoveEmptyEntries))if(s.Length<2048)add(s.Trim());
 return String.Join("\n",links.Values.Take(300));
 }
 static void Import(bool auto){
 if(busy)return;
 if(auto&&(DateTime.UtcNow>until||GetClipboardSequenceNumber()==sequence))return;
 try{
 string html=Clipboard.ContainsText(TextDataFormat.Html)?Clipboard.GetText(TextDataFormat.Html):"";
 string plain=Clipboard.GetText();
 string links=Links(html,plain);
 if(auto&&links.Length==0){Note("未识别到视频。可点击采集书签，再切回软件，或手动导入链接。");return;}
 StopWatching();
 Send("import",auto?links:links+"\n"+plain,null);
 }catch{Note("无法读取剪贴板，请重新复制后点击导入。");}
 }
 static void Search(){
 if(busy)return;
 var word=T("Query").Text.Trim();
 if(word.Length==0||word.Length>300){Note("请输入 1 至 300 个字符的关键词或话题。");return;}
 if(site!="tk"){Send("search",word,null);return;}
 var chrome=new[]{"ProgramFiles","ProgramFiles(x86)","LocalAppData"}.Select(k=>Environment.GetEnvironmentVariable(k)).Where(x=>!String.IsNullOrEmpty(x)).Select(x=>Path.Combine(x,@"Google\Chrome\Application\chrome.exe")).FirstOrDefault(File.Exists);
 try{
 sequence=GetClipboardSequenceNumber();until=DateTime.UtcNow.AddMinutes(5);
 var url="https://www.tiktok.com/search/video?q="+Uri.EscapeDataString(word);
 if(chrome==null)Process.Start(url);else Process.Start(new ProcessStartInfo(chrome,url){UseShellExecute=false});
 Note("复制结果页（Ctrl+A、Ctrl+C）或点采集书签，5 分钟内切回自动导入一次。按 Esc 取消。");
 }catch{StopWatching();Note("无法打开浏览器，请手动搜索并导入链接。");}
 }
 static void Init(){
 w=(Window)XamlReader.Parse(File.ReadAllText("Main.xaml"));
 var icon=new BitmapImage(new Uri(Path.GetFullPath("flower.png")));w.Icon=icon;Find<Image>("Flower").Source=Find<Image>("Petal").Source=icon;
 w.Width=Math.Min(w.Width,SystemParameters.WorkArea.Width);w.Height=Math.Min(w.Height,SystemParameters.WorkArea.Height);
 grid=Find<DataGrid>("List");LoadExcluded();view=new ListCollectionView(data);
 view.Filter=o=>{var r=(Row)o;return excludedView?excluded.Contains(VideoKey(r)):!excluded.Contains(VideoKey(r))&&(r.Views??0)>=Min("Views")&&(r.Likes??0)>=Min("Likes")&&!terms.Any(t=>((r.Title??"")+" "+r.Url).IndexOf(t,StringComparison.OrdinalIgnoreCase)>=0);};
 view.SortDescriptions.Add(new SortDescription("Views",ListSortDirection.Descending));grid.ItemsSource=view;
 grid.MouseDoubleClick+=(s,e)=>{
 try{
 var src=e.OriginalSource as DependencyObject;
 while(src!=null&&!(src is DataGridCell))src=src is Visual?VisualTreeHelper.GetParent(src):LogicalTreeHelper.GetParent(src);
 var cell=src as DataGridCell;
 if(cell!=null&&cell.Column==grid.Columns[2]&&e.ChangedButton==MouseButton.Left){e.Handled=true;OpenPost(cell.DataContext as Row);}
 }catch{Note("打开失败，可右键复制原帖链接。");}};
 grid.AddHandler(Button.ClickEvent,new RoutedEventHandler((s,e)=>{
 var btn=e.OriginalSource as Button;
 if(btn!=null&&btn.Tag as string=="move"&&btn.DataContext is Row)Change(new[]{(Row)btn.DataContext});
 }));
 grid.PreviewMouseRightButtonDown+=(s,e)=>{
 var row=ItemsControl.ContainerFromElement(grid,e.OriginalSource as DependencyObject) as DataGridRow;
 if(row==null)return;var item=row.Item as Row;if(item==null)return;
 var menu=new ContextMenu();var copy=new MenuItem{Header="复制原帖链接"};
 copy.Click+=(a,b)=>{try{Clipboard.SetText(item.Url);Note("已复制原帖链接。");}catch{Note("剪贴板忙，请重试。");}};
 menu.Items.Add(copy);menu.IsOpen=true;e.Handled=true;};
 B("MoveRows").Click+=(s,e)=>Change(Visible().Where(r=>r.Pick));
 B("Excluded").Click+=(s,e)=>{
 excludedView=!excludedView;
 foreach(var name in new[]{"Views","Likes","Words","Hot","Reset"})Find<Control>(name).IsEnabled=!excludedView;
 Update();Note(excludedView?"已排除的视频不会参与分析或下载，恢复后可重新勾选。":"已返回候选列表。");};
 T("Words").TextChanged+=(s,e)=>{terms=T("Words").Text.Split(new[]{',','，',';','；'},StringSplitOptions.RemoveEmptyEntries).Select(t=>t.Trim()).Where(t=>t.Length>0).ToArray();Update();};
 B("Rules").Click+=(s,e)=>{try{Rules();}catch(Exception){Note("无法打开条件筛选，请检查 Rules.xaml。");}};
 Find<CheckBox>("All").Click+=(s,e)=>{bool val=Find<CheckBox>("All").IsChecked==true;changing=true;foreach(var row in Visible())row.Pick=val;changing=false;Update();};
 foreach(var id in new[]{"Views","Likes"})T(id).TextChanged+=(s,e)=>Update();
 B("TK").Click+=(s,e)=>Platform("tk");B("IG").Click+=(s,e)=>Platform("ig");Platform("tk");
 B("Hot").Click+=(s,e)=>{T("Views").Text="100000";T("Likes").Text="0";};
 B("Reset").Click+=(s,e)=>{T("Words").Clear();T("Views").Text=T("Likes").Text="0";};
 B("Search").Click+=(s,e)=>Search();T("Query").KeyDown+=(s,e)=>{if(e.Key==Key.Enter)Search();};
 T("Query").TextChanged+=(s,e)=>L("Hint").Visibility=T("Query").Text.Length==0?Visibility.Visible:Visibility.Hidden;
 B("Login").Click+=(s,e)=>Send("login","",null);
 B("Import").Click+=(s,e)=>Import(false);
 w.Activated+=(s,e)=>Import(true);
 w.PreviewKeyDown+=(s,e)=>{if(e.Key==Key.Escape&&DateTime.UtcNow<until){StopWatching();Note("已取消本次自动导入。");}};
 B("Read").Click+=(s,e)=>Batch("read");B("Save").Click+=(s,e)=>Batch("save");
 B("Story").Click+=(s,e)=>{try{Story();}catch{Note("请检查 Story.xaml。");}};B("Folder").Click+=(s,e)=>Process.Start(Path.GetFullPath("Videos"));Count();
 var python=File.Exists(@"runtime\python.exe")?Path.GetFullPath(@"runtime\python.exe"):Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),@".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe");if(!File.Exists(python))python="python.exe";var start=new ProcessStartInfo(python,"-E -s -B -X utf8 engine.py"+(test?" --check":""));
 start.UseShellExecute=false;start.EnvironmentVariables["PATH"]=Path.GetFullPath("media")+Path.PathSeparator+Environment.GetEnvironmentVariable("PATH");start.CreateNoWindow=true;start.RedirectStandardInput=true;start.RedirectStandardOutput=true;
 worker=new Process{StartInfo=start};
 worker.OutputDataReceived+=(s,e)=>w.Dispatcher.BeginInvoke(new Action(()=>OnLine(e.Data)));
 worker.Start();worker.BeginOutputReadLine();
 w.Closing+=(s,e)=>{if(busy){e.Cancel=true;Note("请等待当前操作结束，若正在登录请先关闭登录窗口。");}};
 w.Closed+=(s,e)=>{try{worker.StandardInput.Close();}catch{}};
 if(test)w.ContentRendered+=(s,e)=>{if(phase==0&&!busy){Snapshot();Send("import","https://www.tiktok.com/@hankgreen1/video/7047596209028074758 https://www.instagram.com/reel/Chunk8-jurw/ https://www.instagram.com/reel/Chunk8-jurw/",null);}};
 new Application{ShutdownMode=ShutdownMode.OnMainWindowClose}.Run(w);
 }
 [STAThread] static void Main(string[] args){
 Directory.SetCurrentDirectory(AppDomain.CurrentDomain.BaseDirectory);test=args.Contains("--check");
 try{Init();}catch(Exception e){File.WriteAllText("startup-error.txt",e.ToString());if(!test)MessageBox.Show(e.Message);}
 }
}




