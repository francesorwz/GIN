// GIN 2 for Windows x64. GPL-3.0-or-later.
using System;
using System.IO;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using System.Runtime.InteropServices;

class Hub : Form {
    const string Build = "VODKA-BUILD-ID:gin2-077-6a4f304;";
    static readonly Color bg = Color.FromArgb(14,17,27), card = Color.FromArgb(26,31,46),
        raised = Color.FromArgb(46,53,74), ink = Color.FromArgb(245,247,252),
        soft = Color.FromArgb(174,186,211), mint = Color.FromArgb(94,238,200),
        gold = Color.FromArgb(255,194,125);
    static readonly string root = AppDomain.CurrentDomain.BaseDirectory,
        bin = Path.Combine(root,"bancada"), logs = Path.Combine(bin,"logs"),
        config = Path.Combine(root,"local.ini"), exe = Path.Combine(bin,"Perfil.exe");
    string game="", home=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"GIN2"),
        legacy="", current="", log="", details="";
    bool existing, busy;
    bool watching;
    TimeSpan previous=TimeSpan.Zero;
    Label folder, notice, status, saves, percent, elapsed, mode;
    Button play, check, warm, inspect, change, file, guide;
    ComboBox resolution, profile;
    CheckBox fg, burst;
    Process child;
    readonly Stopwatch watch = new Stopwatch();
    readonly Timer timer = new Timer { Interval=600 };
    float progress;
    long offset;

    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    static string Str(string path,string key,string fallback) {
        if(!File.Exists(path))return fallback;
        string prefix=key+"=";
        foreach(string row in File.ReadLines(path)) if(row.StartsWith(prefix,StringComparison.Ordinal))
            return row.Substring(prefix.Length).Trim();
        return fallback;
    }
    static bool ValidGame(string p) {
        return !String.IsNullOrEmpty(p) && Path.IsPathRooted(p) &&
            File.Exists(Path.Combine(p,"game_scarlett_master.exe")) && File.Exists(Path.Combine(p,"shaders.rpf"));
    }
    static Font Face(float s,bool bold) {
        return new Font("Segoe UI",s,bold?FontStyle.Bold:FontStyle.Regular,GraphicsUnit.Pixel);
    }
    Label Txt(string text,int x,int y,int w,int h,float size,Color color,bool bold=false) {
        var l=new Label{Text=text,Font=Face(size,bold),ForeColor=color,BackColor=Color.Transparent,
            AutoEllipsis=true,UseMnemonic=false,TextAlign=ContentAlignment.MiddleLeft};
        l.SetBounds(x,y,w,h);Controls.Add(l);return l;
    }
    Button Btn(string text,int x,int y,int w,int h,EventHandler on,bool primary=false) {
        var b=new Button{Text=text,Font=Face(primary?17:14,true),FlatStyle=FlatStyle.Flat,
            BackColor=primary?mint:raised,ForeColor=primary?bg:ink,Cursor=Cursors.Hand,UseVisualStyleBackColor=false};
        b.FlatAppearance.BorderSize=0;
        b.FlatAppearance.MouseOverBackColor=primary?Color.FromArgb(139,255,220):Color.FromArgb(62,73,98);
        b.SetBounds(x,y,w,h);b.Click+=on;Controls.Add(b);return b;
    }
    ComboBox Pick(int x,int y,int w,string[] items) {
        var c=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList,BackColor=raised,ForeColor=ink,
            FlatStyle=FlatStyle.Flat,Font=Face(16,false),IntegralHeight=true,DrawMode=DrawMode.OwnerDrawFixed,ItemHeight=32};
        c.Items.AddRange(items);c.SelectedIndex=0;
        c.DrawItem+=(s,e)=>{if(e.Index<0)return;
            using(var brush=new SolidBrush((e.State&DrawItemState.Selected)!=0?Color.FromArgb(54,67,88):raised))
                e.Graphics.FillRectangle(brush,e.Bounds);
            TextRenderer.DrawText(e.Graphics,c.Items[e.Index].ToString(),c.Font,
                new Rectangle(e.Bounds.X+10,e.Bounds.Y,e.Bounds.Width-10,e.Bounds.Height),ink,
                TextFormatFlags.Left|TextFormatFlags.VerticalCenter|TextFormatFlags.EndEllipsis);};
        c.SetBounds(x,y,w,38); Controls.Add(c);return c;
    }
    CheckBox Toggle(string text,int x,int y,int w,bool enabled) {
        var b=new CheckBox{Text="  "+text,Checked=enabled,ForeColor=ink,BackColor=card,
            Font=Face(15,false),Cursor=Cursors.Hand};b.SetBounds(x,y,w,31);Controls.Add(b);return b;
    }
    protected override void OnPaint(PaintEventArgs e) {
        base.OnPaint(e);Graphics g=e.Graphics;
        g.SmoothingMode=SmoothingMode.AntiAlias;
        using(var c=new SolidBrush(card)){
            g.FillRectangle(c,30,164,452,300);g.FillRectangle(c,498,164,432,300);
            g.FillRectangle(c,30,479,900,86);
        }
        using(var sky=new LinearGradientBrush(new Rectangle(0,0,960,144),Color.FromArgb(22,27,48),Color.FromArgb(54,37,81),0f))
            g.FillRectangle(sky,0,0,960,144);
        using(var sun=new LinearGradientBrush(new Rectangle(0,19,110,112),Color.FromArgb(255,203,133),Color.FromArgb(239,97,148),90f))
            g.FillEllipse(sun,711,19,112,112);
        using(var cut=new Pen(Color.FromArgb(56,39,80),3))for(int y=78;y<131;y+=9)g.DrawLine(cut,705,y,830,y);
        using(var city=new SolidBrush(Color.FromArgb(21,24,45))){
            int[] heights={22,35,44,32,65,72,38,26,48,39,66,31,19,24,14,11,10,12,17,16,33,38,70,60,31,41,53,76,33,28};
            for(int i=0;i<heights.Length;i++){
                int x=420+19*i,h=heights[i];
                g.FillRectangle(city,x,137-h,20,h+7);
                for(int j=5;j<h-4;j+=7)if((i+j)%3==0)g.FillRectangle(Brushes.CadetBlue,x+6,137-h+j,4,2);
            }
        }
        using(var road=new Pen(mint,2)){
            g.DrawLine(road,617,143,759,116);g.DrawLine(road,883,143,772,116);
        }
        using(var line=new SolidBrush(raised))g.FillRectangle(line,522,409,382,6);
        using(var fill=new SolidBrush(mint))g.FillRectangle(fill,522,409,(int)(382*progress),6);
    }
    Hub() {
        SetStyle(ControlStyles.OptimizedDoubleBuffer|ControlStyles.AllPaintingInWmPaint,true);
        Text="GIN 2   /   Ivy Bridge"; AutoScaleMode=AutoScaleMode.None;
        FormBorderStyle=FormBorderStyle.FixedSingle;MaximizeBox=false;BackColor=bg;ForeColor=ink;
        ClientSize=new Size(960,661);StartPosition=FormStartPosition.CenterScreen;
        var icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);if(icon!=null)Icon=icon;
        game=Str(config,"game","");home=Str(config,"home",home);
        legacy=Str(config,"legacyLock","");existing=Str(config,"protected","0")=="1";
        Txt("GIN",33,10,144,88,60,ink,true);Txt("2",177,10,88,88,60,mint,true);
        Txt("IVY BRIDGE     /     VODKA  0.7.7     /     RC 1",38,90,370,32,14,soft,true);
        Txt("Configuração",54,180,370,32,21,ink,true);
        Txt("Imagem",54,222,390,22,14,soft,true);
        resolution=Pick(54,247,402,new[]{"1080p   /   DLSS Qualidade","720p   /   DLSS Equilibrado","720p   /   Economia de memória"});
        Txt("Processador",54,297,390,22,14,soft,true);
        profile=Pick(54,322,402,new[]{"P   /   Tradução em paralelo","Q   /   Tradução direta"});
        fg=Toggle("Frame Gen 2×",54,376,178,true);
        burst=Toggle("Leitura antecipada",242,376,214,true);
        mode=Txt("",54,412,402,38,13,soft);
        resolution.SelectedIndexChanged+=(s,e)=>ModeText();
        profile.SelectedIndexChanged+=(s,e)=>ModeText();ModeText();
        Txt("Preparação",522,180,220,32,21,ink,true);
        elapsed=Txt("00:00",818,184,86,27,16,soft,true);elapsed.TextAlign=ContentAlignment.MiddleRight;
        saves=Txt("",522,226,382,24,15,mint,true);
        notice=Txt("",522,255,382,53,15,soft);
        status=Txt("",522,312,382,46,15,ink,true);
        percent=Txt("Sem tarefa em andamento",522,364,382,34,14,soft);
        file=Btn("Logs",522,424,82,29,(s,e)=>Open(logs));
        inspect=Btn("Desempenho",615,424,140,29,(s,e)=>Open(Path.Combine(bin,"Painel.html")));
        guide=Btn("Guia",766,424,138,29,(s,e)=>Open(Path.Combine(bin,"Guia.html")));
        Txt("Pasta do jogo",54,490,600,25,15,ink,true);
        folder=Txt("",54,518,685,31,14,soft);
        change=Btn("Selecionar...",756,501,148,43,(s,e)=>Choose());
        check=Btn("Verificar instalação",30,585,227,52,(s,e)=>BeginTask("check"));
        warm=Btn("Aquecer shaders",270,585,231,52,(s,e)=>BeginTask("aquecer"));
        play=Btn("Jogar",515,585,415,52,(s,e)=>BeginTask("jogar"),true);
        timer.Tick+=(s,e)=>Tick();
        FormClosing+=(s,e)=>{if(busy && !watching && e.CloseReason==CloseReason.UserClosing){
            e.Cancel=true;status.Text="Aguarde a tarefa terminar antes de fechar o Hub."; }};
        RefreshInfo();
    }
    void ModeText(){
        mode.Text=resolution.SelectedIndex==2?"Alvo de 2816 MiB para reduzir a pressão de memória.":
            (profile.SelectedIndex==0?"Detalhe completo   ·   Reflex ligado   ·   30 FPS base":"Modo direto para comparar travadas ao dirigir.");
    }
    void Open(string p){
        try{if(File.Exists(p)||Directory.Exists(p))Process.Start(new ProcessStartInfo(p){UseShellExecute=true});
            else status.Text="O relatório aparece depois de uma sessão monitorada.";}
        catch(Exception ex){status.Text=ex.Message;}
    }
    void Choose() {
        using(var d=new FolderBrowserDialog{Description="Escolha a pasta com o executável do jogo e shaders.rpf.",ShowNewFolderButton=false}){
            if(d.ShowDialog()!=DialogResult.OK)return;
            if(!ValidGame(d.SelectedPath)){status.Text="Pasta inválida. Confira o executável e shaders.rpf.";return;}
            try{game=d.SelectedPath;
                var lines=File.Exists(config)?File.ReadAllLines(config).Where(l=>!l.StartsWith("game=")).ToList():new System.Collections.Generic.List<string>();
                lines.Add("game="+game);
                File.WriteAllLines(config,lines,Encoding.UTF8);RefreshInfo();
            }catch(Exception ex){status.Text=ex.Message;}
        }
    }
    void RefreshInfo() {
        folder.Text=String.IsNullOrEmpty(game)?"Selecione uma cópia local compatível.":game;
        saves.Text=existing?"Biblioteca local protegida":"Biblioteca independente";
        notice.Text=existing?"O Hub confere os saves antes de iniciar. As versões anteriores ficam separadas.":"O progresso fica em uma pasta própria do GIN 2. Os saves de outros programas não são importados.";
        status.Text=!ValidGame(game)?"Selecione a pasta do jogo.":!File.Exists(Path.Combine(bin,"vodka.exe"))?"Motor ausente. Confira a instalação.":"Pronto para verificar a instalação.";
        inspect.Enabled=true;
    }
    string Args(string command) {
        return String.Join(" ",command,profile.SelectedIndex==0?"P":"Q",new[]{"1080","720","leve"}[resolution.SelectedIndex],fg.Checked?"2x":"off",burst.Checked?"1":"0");
    }
    void Enable(bool yes) {
        foreach(Control b in new Control[]{resolution,profile,fg,burst,play,check,warm,change}) b.Enabled=yes;
        busy=!yes;
    }
    // Opening a second Hub during an offline preparation should show the
    // existing worker's progress. Never signal or terminate that process.
    bool WatchWarmup() {
        if(!Directory.Exists(logs))return false;
        foreach(var item in Process.GetProcessesByName("Perfil")){
            try{
                if(!String.Equals(item.MainModule.FileName,exe,StringComparison.OrdinalIgnoreCase))continue;
                var start=item.StartTime.ToUniversalTime();
                string match=Directory.GetFiles(logs,"aquecer-"+item.Id+"-*.log")
                    .FirstOrDefault(path=>Math.Abs((File.GetCreationTimeUtc(path)-start).TotalSeconds)<10);
                if(match==null || item.HasExited)continue;
                previous=DateTime.UtcNow-start;current="aquecer";log=match;
                watching=true;child=item;Enable(false);watch.Restart();timer.Start();
                status.Text="Acompanhando o aquecimento em andamento";
                Tick();return true;
            }catch(System.ComponentModel.Win32Exception){}catch(InvalidOperationException){}catch(IOException){}
            finally{if(child!=item)item.Dispose();}
        }
        return false;
    }
    void BeginTask(string cmd) {
        if(busy)return;
        if(!ValidGame(game)){status.Text="Selecione uma pasta de jogo válida.";return;}
        if(!File.Exists(exe)||!File.Exists(Path.Combine(bin,"vodka.exe"))){status.Text="Motor ou perfil ausente. Confira a instalação.";return;}
        if(cmd=="jogar" && MessageBox.Show("Iniciar o jogo agora com o perfil selecionado?","GIN 2",MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return;
        try {
            Directory.CreateDirectory(logs);
            var info=new ProcessStartInfo(exe,Args(cmd)){WorkingDirectory=bin,UseShellExecute=false,CreateNoWindow=true};
            info.EnvironmentVariables["GIN_HOME"]=home;
            info.EnvironmentVariables["GIN_GAME"]=game;
            if(existing)info.EnvironmentVariables["GIN_EXISTING"]="1";else info.EnvironmentVariables.Remove("GIN_EXISTING");
            if(legacy!="")info.EnvironmentVariables["GIN_LEGACY_LOCK"]=legacy;else info.EnvironmentVariables.Remove("GIN_LEGACY_LOCK");
            child=Process.Start(info);Enable(false);current=cmd;watching=false;previous=TimeSpan.Zero;
            progress=0;offset=0;log="";details="";watch.Restart();
            status.Text=cmd=="aquecer"?"Lendo os shaders disponíveis...":cmd=="check"?"Verificando arquivos e saves...":"Preparando a partida...";
            percent.Text="Aguardando leitura do motor";timer.Start();Invalidate();
        }catch(Exception ex){Enable(true);status.Text=ex.Message;}
    }
    void Parse(string line) {
        Match m=Regex.Match(line,@"^PROGRESS\s+(\d+)/(\d+)");
        if(m.Success){
            int n=int.Parse(m.Groups[1].Value),total=int.Parse(m.Groups[2].Value);
            if(total>0){progress=Math.Min(1f,(float)n/total);
                percent.Text=String.Format("{0:N0} de {1:N0} shaders   ·   {2:P0}",n,total,progress);}
            status.Text="Preparando shaders no modo rápido"; return;
        }
        m=Regex.Match(line,@"unique shaders: (\d+), processed: (\d+)");
        if(m.Success)percent.Text=m.Groups[2].Value+" processados   ·   "+m.Groups[1].Value+" encontrados";
        if(line.StartsWith("Preflight SARC0015 "))saves.Text="Save automático validado   ·   "+line.Split(' ')[2];
        if(line.StartsWith("Processo ")){status.Text="Partida em andamento";percent.Text="Ctrl + Alt + 7 marca um problema de textura.";}
        if(line.StartsWith("prepared "))details=line.Substring(8).Trim().Split('(')[0].Trim();
        if(line.StartsWith("Falha:"))details=line;
    }
    void ReadLog(bool done) {
        if(log.Length==0)log=Directory.GetFiles(logs,(current=="check"?"config":current=="aquecer"?"aquecer":"hub")+"-"+child.Id+"-*.log")
            .OrderByDescending(p=>File.GetLastWriteTimeUtc(p)).FirstOrDefault()??"";
        if(log=="" || (current=="jogar" && offset>131072 && !done))return;
        using(var f=new FileStream(log,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)){
            if(done && f.Length-offset>262144)offset=f.Length-262144;
            f.Position=offset;var chunk=new byte[Math.Min(262144L,f.Length-offset)];
            int got=f.Read(chunk,0,chunk.Length);
            if(got==0)return;
            int end=done?got:Array.LastIndexOf<byte>(chunk,10,got-1,got)+1;
            if(end>0){offset+=end;foreach(string line in Encoding.UTF8.GetString(chunk,0,end).Split('\n'))Parse(line.TrimEnd());}
        }
    }
    void Tick(){
        var t=previous+watch.Elapsed;elapsed.Text=((int)t.TotalMinutes).ToString("00")+":"+t.Seconds.ToString("00");
        bool done=child.HasExited;
        try{ReadLog(done);}catch(IOException){}catch(UnauthorizedAccessException){}
        if(done) {
            timer.Stop();watch.Stop();
            bool ok=watching ? details.Contains("shaders") && !details.StartsWith("Falha:") : child.ExitCode==0;
            child.Dispose();child=null;Enable(true);
            inspect.Enabled=true;
            status.Text=ok?(current=="check"?"Verificação concluída sem abrir o jogo.":current=="aquecer"?"Aquecimento concluído.":"Sessão encerrada."):"Tarefa interrompida. Confira os logs.";
            percent.Text=details!=""?details:ok?"Concluído em "+elapsed.Text:"Confira os arquivos da instalação.";
            progress=ok?1:0;
        }
        Invalidate(new Rectangle(522,409,382,6));
    }
    int Verify(bool render){
        if(Args("check")!="check P 1080 2x 1")return 2;
        Parse("PROGRESS 128/256");if(progress!=0.5f)return 3;
        Parse("Preflight SARC0015 v1 bytes=10");if(!saves.Text.EndsWith("v1"))return 4;
        profile.SelectedIndex=1;resolution.SelectedIndex=2;fg.Checked=false;burst.Checked=false;
        if(Args("aquecer")!="aquecer Q leve off 0")return 5;
        profile.SelectedIndex=resolution.SelectedIndex=0;fg.Checked=burst.Checked=true;
        progress=0;RefreshInfo();percent.Text="Sem tarefa em andamento";
        if(render){
            folder.Text="Selecione a pasta do jogo no seu PC";
            Opacity=0;ShowInTaskbar=false;StartPosition=FormStartPosition.Manual;
            Location=new Point(-4096,-4096);Show();Application.DoEvents();
            using(var bmp=new Bitmap(Width,Height)){DrawToBitmap(bmp,new Rectangle(Point.Empty,Size));bmp.Save(Path.Combine(root,"Hub-preview.png"));}
            Hide();
        }
        return Build.Contains("6a4f304")?0:6;
    }
    [STAThread] static int Main(string[] args) {
        try {
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
        SetProcessDPIAware();Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
        using(var app=new Hub()){
            if(args.Length>0 && args[0]=="--watch-test")return app.WatchWarmup() && app.progress>0 ? 0 : 7;
            if(args.Length>0)return args[0]=="--self-test"?app.Verify(args.Contains("--preview")):64;
            app.WatchWarmup();
            Application.Run(app);return 0;
        }
        } catch(Exception ex) {
            try{Directory.CreateDirectory(logs);File.AppendAllText(Path.Combine(logs,"Hub-errors.txt"),ex.ToString()+"\r\n");}catch{}
            if(args.Length==0)MessageBox.Show(ex.Message,"GIN 2");
            return 10;
        }
    }
}
