using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Diagnostics;
using System.IO;
using System.Text;
partial class Desktop {
 static Window ai;
 static string generated="";
 static T Field<T>(string id){return (T)ai.FindName(id);}
 static void Message(string text){Field<TextBlock>("Message").Text=text;}
 static void Story(){
 if(busy)return;
 StopWatching();
 if(ai!=null){ai.ShowDialog();return;}
 ai=(Window)XamlReader.Parse(File.ReadAllText("Story.xaml"));
 ai.Owner=w;ai.Background=w.Background;ai.Icon=w.Icon;
 ai.Resources[typeof(Button)]=w.Resources[typeof(Button)];
 ai.Resources[typeof(TextBox)]=w.Resources[typeof(TextBox)];
 var file=Field<TextBox>("FileName");var output=Field<TextBox>("Result");
 Field<Button>("Browse").Click+=(s,e)=>{
 var dialog=new Microsoft.Win32.OpenFileDialog{InitialDirectory=Path.GetFullPath("Videos"),Filter="视频|*.mp4;*.mov;*.mkv;*.avi;*.webm;*.m4v"};
 if(dialog.ShowDialog(ai)==true){file.Text=dialog.FileName;output.Clear();generated="";Message("视频已选择。点击一键生成后发送至 Gemini。");}
 };
 Field<Button>("Go").Click+=(s,e)=>{
 if(busy)return;
 if(!File.Exists(file.Text)){Message("请先选择视频。");return;}
 var key=Field<PasswordBox>("Secret").Password;
 if(key.Length==0&&String.IsNullOrEmpty(Environment.GetEnvironmentVariable("GEMINI_API_KEY"))){Message("请填写 Gemini API Key。");return;}
 try{
 var request=new{op="story",file=file.Text,key=key,model=Field<TextBox>("Model").Text,brief=Field<TextBox>("Brief").Text};
 var bytes=Encoding.UTF8.GetBytes(json.Serialize(request)+"\n");
 Message("生成中…");StoryLock(true);
 worker.StandardInput.BaseStream.Write(bytes,0,bytes.Length);worker.StandardInput.BaseStream.Flush();
 }catch{StoryLock(false);Message("后台不可用，请重启。");}
 };
 Field<Button>("Output").Click+=(s,e)=>{try{Directory.CreateDirectory("Scripts");Process.Start(Path.GetFullPath("Scripts"));}catch{Message("无法打开脚本目录。");}};
 foreach(var name in new[]{"Copy","Prompt"})Field<Button>(name).Click+=(s,e)=>{
 try{var str=name=="Copy"?output.Text:generated;if(str.Length>0){Clipboard.SetText(str);Message("已复制。");}}catch{Message("复制失败，请手动选择文本。");}};
 ai.Closing+=(s,e)=>{if(w.IsVisible){e.Cancel=true;if(!busy)ai.Hide();else Message("请等待生成完成。");}};
 ai.ShowDialog();
 }
 static void StoryLock(bool value){
 Lock(value);
 foreach(var id in new[]{"Go","Browse","Model","Secret","Brief"})Field<Control>(id).IsEnabled=!value;
 }
}
