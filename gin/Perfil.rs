#![windows_subsystem = "windows"]
use std::{
    fs::{self, File, OpenOptions},
    io::{self, Write},
    os::windows::{
        fs::{MetadataExt, OpenOptionsExt},
        process::CommandExt,
    },
    path::Path,
    process::Command,
};
fn ordinary(p: &Path) -> io::Result<()> {
    let meta = fs::symlink_metadata(p)?;
    if !meta.is_dir() || meta.file_attributes() & 1024 != 0 {
        return Err(io::Error::other("pasta ausente ou redirecionada"));
    }
    Ok(())
}
#[allow(dead_code)]
#[path = "../crates/larp-hle/src/modules/xgamesave/layout.rs"]
mod layout;
fn check_slots(data: &Path, log: &mut File) -> io::Result<()> {
    let provider =
        data.join("7952987A/saves/0009000000000001/00000000-0000-0000-0000-00007952987a");
    ordinary(data)?;
    ordinary(&provider)?;
    let mut n = 0;
    for f in fs::read_dir(&provider)? {
        let dir = f?.path();
        if !dir.is_dir() {
            continue;
        }
        ordinary(&dir)?;
        let mut versions = Vec::new();
        for e in fs::read_dir(&dir)? {
            let e = e?;
            if let Some(num) = layout::version_number(&e.file_name().to_string_lossy()) {
                versions.push((num, e.path()));
            }
        }
        versions.sort_unstable();
        for (num, path) in versions.into_iter().rev() {
            let Some(m) = layout::complete_manifest(&path)? else {
                continue;
            };
            if m.name.starts_with("SARC") {
                let read = |key: &str| -> io::Result<Vec<u8>> {
                    let i = m
                        .blobs
                        .iter()
                        .position(|k| k == key)
                        .ok_or_else(|| io::Error::other("blob ausente"))?;
                    if m.blob_sizes[i] > layout::QUOTA {
                        return Err(io::Error::other("tamanho invalido"));
                    }
                    fs::read(path.join(i.to_string()))
                };
                let hdr = read("Save Game Header")?;
                let payload = read("Save Game Data")?;
                if !payload.starts_with(b"ASAV")
                    || hdr.get(4..8) != Some((payload.len() as u32).to_le_bytes().as_slice())
                {
                    return Err(io::Error::other("cabecalho de save divergente"));
                }
                writeln!(log, "Preflight {} v{} bytes={}", m.name, num, payload.len())?;
                n += 1;
            }
            break;
        }
    }
    if n == 0 && std::env::var_os("GIN_EXISTING").is_some() {
        return Err(io::Error::other(
            "Nenhum slot local. Inicializacao cancelada.",
        ));
    }
    Ok(())
}
fn lock_tree(dir: &Path, held: &mut Vec<File>, log: &mut File) -> io::Result<()> {
    for item in fs::read_dir(dir)? {
        let e = item?;
        let m = e.metadata()?;
        if m.file_attributes() & 1024 != 0 {
            return Err(io::Error::other("reparse point"));
        }
        if m.is_dir() {
            lock_tree(&e.path(), held, log)?;
        } else {
            match OpenOptions::new().read(true).share_mode(1).open(e.path()) {
                Ok(f) => held.push(f),
                Err(err) => {
                    writeln!(log, "{:?}: {err}", e.path())?;
                    return Err(err);
                }
            }
        }
    }
    Ok(())
}
// Read-only memory preflight.
fn memory_snapshot(log: &mut File) -> io::Result<()> {
    #[repr(C)]
    struct MemoryStatus {
        len: u32,
        load: u32,
        total: u64,
        free: u64,
        page: u64,
        commit: u64,
        virt: u64,
        avail: u64,
        ext: u64,
    }
    #[link(name = "kernel32")]
    extern "system" {
        fn GlobalMemoryStatusEx(p: *mut MemoryStatus) -> i32;
    }
    let mut s = MemoryStatus {
        len: std::mem::size_of::<MemoryStatus>() as u32,
        load: 0,
        total: 0,
        free: 0,
        page: 0,
        commit: 0,
        virt: 0,
        avail: 0,
        ext: 0,
    };
    // SAFETY: valid writable MEMORYSTATUSEX for the duration of the call.
    if unsafe { GlobalMemoryStatusEx(&mut s) } != 0 {
        writeln!(
            log,
            "RAM_LIVRE_MIB={} COMMIT_LIVRE_MIB={}",
            s.free >> 20,
            s.commit >> 20
        )?;
        if s.free < (2048 << 20) {
            writeln!(
                log,
                "Pouca RAM livre antes da carga. Observe a leitura de disco."
            )?;
        }
    }
    Ok(())
}
fn run(log: &mut File) -> io::Result<()> {
    let _mutex = OpenOptions::new()
        .create(true)
        .truncate(false)
        .write(true)
        .share_mode(0)
        .open("logs/rodando.lock")?;
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [action, profile, quality, fg, burst] = &args[..] else {
        return Err(io::Error::other("Use GIN Hub"));
    };
    if !matches!(action.as_str(), "check" | "aquecer" | "jogar")
        || !matches!(profile.as_str(), "P" | "Q")
        || !matches!(quality.as_str(), "1080" | "720" | "leve")
        || !matches!(fg.as_str(), "2x" | "off")
        || !matches!(burst.as_str(), "0" | "1")
    {
        return Err(io::Error::other("opcao invalida"));
    }
    let check = action == "check";
    let warm = action == "aquecer";
    let game_dir = std::env::var_os("GIN_GAME")
        .ok_or_else(|| io::Error::other("Selecione a pasta do jogo"))?;
    let library =
        std::env::var_os("GIN_HOME").ok_or_else(|| io::Error::other("Defina a biblioteca"))?;
    let g = Path::new(&game_dir);
    let home = Path::new(&library);
    if !g.is_absolute() || !home.is_absolute() || !g.join("game_scarlett_master.exe").is_file() {
        return Err(io::Error::other("Pasta do jogo invalida"));
    }
    ordinary(g)?;
    let game_path = g.canonicalize()?;
    // Never stage files inside the game directory.
    if home.starts_with(g)
        || home
            .components()
            .any(|p| matches!(p, std::path::Component::ParentDir))
    {
        return Err(io::Error::other(
            "Escolha uma biblioteca fora da pasta do jogo",
        ));
    }
    let existing = home
        .ancestors()
        .find(|p| p.is_dir())
        .ok_or_else(|| io::Error::other("Unidade indisponivel"))?;
    if existing.canonicalize()?.starts_with(&game_path) {
        return Err(io::Error::other("Pasta reservada"));
    }
    let root = std::env::current_dir()?;
    let app = root.join("vodka.exe");
    let cache = home.join("cache");
    let data = home.join("Dados");
    let protected = std::env::var_os("GIN_EXISTING").is_some();
    if protected {
        ordinary(home)?;
        ordinary(&cache)?;
        ordinary(&data)?;
    }
    for d in [home, &cache, &data] {
        if !d.exists() {
            fs::create_dir_all(d)?;
        }
        ordinary(d)?;
    }
    let _other = if let Some(path) = std::env::var_os("GIN_LEGACY_LOCK") {
        Some(OpenOptions::new().read(true).share_mode(0).open(path)?)
    } else {
        None
    };
    let _lib = if check {
        None
    } else {
        Some(
            OpenOptions::new()
                .write(true)
                .create(true)
                .truncate(false)
                .share_mode(0)
                .open(home.join("gin.lock"))?,
        )
    };
    let mut proc = Command::new(app);
    for (key, _) in std::env::vars_os() {
        if ["LARP_", "VODKA_", "DARNER_", "VICTORY_", "IVY_"]
            .iter()
            .any(|prefix| key.to_string_lossy().to_uppercase().starts_with(prefix))
        {
            proc.env_remove(key);
        }
    }
    proc.creation_flags(0x08000000)
        .env("LARP_GAME_DIR", g)
        .env("LARP_CACHE_DIR", &cache)
        .env("LARP_DATA_DIR", &data)
        .env("LARP_SHADER_REPLACE", root.join("shader-replace"))
        .env("LARP_FRAME_GENERATOR", "dlss")
        .env("LARP_TEXTURE_DETAIL", "full")
        .env("LARP_FRAME_RATE", "30")
        .env("LARP_LAZY_PIPELINES", "0")
        .env("VODKA_BATCH_DETILE", "1")
        .env("LARP_ADAPTIVE_MIP_LIMITS", "hdd")
        .env("LARP_TEXTURE_AT_CACHE", "1")
        .env("LARP_DSTORAGE_CACHE_GB", "2")
        .env("LARP_KEPT_MIPS_MB", "384")
        .env("LARP_DLSS_PATH", root.join("dlss"))
        .env("LARP_STREAMLINE_DIR", root.join("streamline"))
        .env("LARP_UPSCALER", "dlss")
        .env("LARP_SHARPENING", "0.2")
        .env("LARP_DEPTH_OF_FIELD", "off")
        .env("LARP_HEAT_HAZE", "off")
        .env("LARP_RR", "off")
        .env("LARP_MEM_LOG", "1")
        .env("VODKA_SCOPED_BARRIERS", "0")
        .env("LARP_CULL_FIRST", "1")
        .env("LARP_HITCH_MS", "100")
        .env("LARP_HOST_RAM_FLOOR_MB", "768")
        .env("LARP_LOG", "info");
    let direct = profile == "Q";
    let small = quality != "1080";
    let budget = if quality == "leve" { "2816" } else { "4096" };
    let variant = if small { "stream720" } else { "completo" };
    proc.env(
        "LARP_RESOLUTION",
        if small { "1280x720" } else { "1920x1080" },
    )
    .env(
        "LARP_UPSCALER_SCALE",
        if small { "0.58" } else { "0.6666666666666666" },
    )
    .env("LARP_FRAME_GENERATION", fg)
    .env("IVY_EARLY_BURST", burst)
    .env("LARP_DSTORAGE_ZLIB_CAP_MB", "2048")
    .env("LARP_KEEP_MIN_FREE_MB", "6144")
    .env("IVY_P2", "1")
    .env("IVY_OBJECT_LOD", "1")
    .env("LARP_THIN_STREAM_YIELD", "1")
    .env("IVY_STREAM", "1")
    .env("IVY_NATIVE_CULL", "1")
    .env("LARP_PRELOAD_NO_DEPTH", "drawn")
    .env("LARP_CUT_PSO_PRELOAD", "0")
    .env("LARP_WARM_SIBLINGS", "0")
    .env("LARP_ASYNC_COMPUTE", "1")
    .env("LARP_GPU_DETILE", "1")
    .env("LARP_INFLATE_CACHE_MB", "128")
    .env("LARP_INFLATE_STATS", "1")
    .env("LARP_DRAW_SCALE", "0.8")
    .env("LARP_CROWD_DENSITY", "0.10")
    .env("LARP_TRAFFIC_DENSITY", "0.25")
    .env("LARP_REFLEX", "on")
    .env("LARP_SUBRENDER_WORKERS", "6")
    .env("LARP_DEFER_LISTS", if direct { "0" } else { "1" })
    .env("IVY_FRAME_LOG", "1")
    .env("IVY_VRAM_GUARD", "1")
    .env("LARP_THIN_TRACE_MS", "0")
    .env("LARP_IVY_GEOMETRY_WAIT_MS", "0");
    if !direct {
        proc.env("IVY_BATCH_REUSE", "1")
            .env("LARP_THIN_THREADS", "3")
            .env("LARP_THIN_PRIORITY", "demand");
    }
    writeln!(log, "GIN2 {profile}111000000")?;
    writeln!(log, "GIN_TEXTURAS={variant}")?;
    writeln!(log, "GIN_QUALITY={quality}")?;
    writeln!(log, "STREAM_BUDGET_MB={budget}")?;
    writeln!(log, "GIN 2 | Ivy Bridge | VODKA 0.7.7 | 6a4f304")?;
    memory_snapshot(log)?;
    for (k, v) in proc.get_envs() {
        if let Some(val) = v {
            writeln!(log, "env {}={}", k.to_string_lossy(), val.to_string_lossy())?;
        }
    }
    for file in [
        "vodka.exe",
        "SDL3.dll",
        "streamline/sl.dlss_g.dll",
        "streamline/sl.reflex.dll",
        "streamline/nvngx_dlssg.dll",
        "dlss/nvngx_dlss.dll",
        "shader-replace",
        "D3D12/D3D12Core.dll",
    ] {
        if !root.join(file).try_exists()? {
            return Err(io::Error::other(format!("ausente {file}")));
        }
    }
    if protected
        || data
            .join("7952987A/saves/0009000000000001/00000000-0000-0000-0000-00007952987a")
            .is_dir()
    {
        check_slots(&data, log)?;
    } else {
        writeln!(log, "Biblioteca nova, nenhum save importado")?;
    }
    if protected && !data.join("7952987A/settings.ini").is_file() {
        return Err(io::Error::other("settings.ini"));
    }
    let mut held = Vec::new();
    lock_tree(g, &mut held, log)?;
    writeln!(log, "Arquivos protegidos {}", held.len())?;
    if warm {
        writeln!(
            log,
            "Modo offline prepare-shaders {}, 3 tarefas, sem iniciar partida",
            warm_mode()
        )?;
    }
    let result = proc.arg("config").output()?;
    let s = String::from_utf8_lossy(&result.stdout);
    log.write_all(&result.stdout)?;
    log.write_all(&result.stderr)?;
    if s.contains("POLICY VIOLATION")
        || !result.status.success()
        || ![cache.clone(), data, g.to_path_buf()]
            .iter()
            .all(|p| s.contains(p.to_str().unwrap()))
    {
        return Err(io::Error::other("config"));
    }
    if check {
        return Ok(());
    }
    // Discard config arguments before spawning a child.
    let mut run_cmd = Command::new(proc.get_program());
    run_cmd.creation_flags(0x08000000);
    for (k, v) in proc.get_envs() {
        if let Some(val) = v {
            run_cmd.env(k, val);
        } else {
            run_cmd.env_remove(k);
        }
    }
    let mut game = run_cmd;
    if warm {
        return warm_gpu(game, &cache, g, log);
    }
    if action != "jogar" {
        return Err(io::Error::other("modo invalido"));
    }
    game.arg("run");
    game.args(["--stream-budget", budget]);
    let mut child = game
        .arg(g.join("game_scarlett_master.exe"))
        .args(["--execute", "--console", "series-s"])
        .stdout(log.try_clone()?)
        .stderr(log.try_clone()?)
        .spawn()?;
    let pid = child.id();
    let _ = writeln!(log, "Processo {pid}");
    let monitor = match python(&root, "Medir.py", Some(pid)) {
        Ok(child) => child,
        Err(error) => {
            let _ = writeln!(log, "Monitor indisponivel {error}");
            None
        }
    };
    let status = child.wait()?;
    // Wait for the monitor to flush its last counters before indexing the
    // session. Never let an external process delay the UI indefinitely.
    if let Some(mut monitor) = monitor {
        let start = std::time::Instant::now();
        loop {
            match monitor.try_wait() {
                Ok(Some(s)) if s.success() => break,
                Ok(Some(s)) => {
                    let _ = writeln!(log, "Monitor terminou com {s}");
                    break;
                }
                Ok(None) if start.elapsed().as_secs() < 4 => {
                    std::thread::sleep(std::time::Duration::from_millis(50));
                }
                remaining => {
                    let _ = writeln!(log, "Monitor pendente {remaining:?}");
                    break;
                }
            }
        }
    }
    writeln!(log, "Fim {status:?}")?;
    let _ = log.flush();
    if let Err(error) = python(&root, "Resumo.py", None) {
        let _ = writeln!(log, "Resumo indisponivel {error}");
    }
    if !status.success() {
        return Err(io::Error::other("jogo"));
    }
    Ok(())
}
// The offline branch never receives the command used to start the title.
fn warm_mode() -> &'static str {
    "fast"
}
fn warm_gpu(mut tool: Command, cache: &Path, g: &Path, log: &mut File) -> io::Result<()> {
    let known = cache.join("pipelines/created-shaders.bin");
    let content = g.join("shaders.rpf");
    for path in std::iter::once(&content).chain(known.exists().then_some(&known)) {
        let info = fs::symlink_metadata(path)?;
        if !info.is_file() || info.file_attributes() & 1024 != 0 || info.len() == 0 {
            return Err(io::Error::other(format!(
                "Entrada inválida {}",
                path.display()
            )));
        }
    }
    tool.args([
        "prepare-shaders",
        "--prepare-mode",
        warm_mode(),
        "--jobs",
        "3",
    ]);
    if known.is_file() {
        tool.arg(known);
    }
    tool.arg(content);
    writeln!(log, "Verificando shaders, sem abrir o jogo")?;
    log.flush()?;
    use std::{
        io::{BufRead, BufReader},
        process::Stdio,
    };
    let mut child = tool
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::from(log.try_clone()?))
        .spawn()?;
    let mut prepared = 0usize;
    let mut failure = None;
    // Drain stdout even on log failure, so that the child cannot block on a full pipe.
    let mut reader = BufReader::new(child.stdout.take().expect("piped stdout"));
    let mut line = Vec::new();
    loop {
        line.clear();
        match reader.read_until(b'\n', &mut line) {
            Ok(0) => break,
            Err(e) => {
                failure = Some(e);
                break;
            }
            Ok(_) => {}
        }
        if failure.is_none() {
            failure = log.write_all(&line).and_then(|_| log.flush()).err();
        }
        if let Some(n) = String::from_utf8_lossy(&line)
            .strip_prefix("prepared")
            .and_then(|s| s.trim().split_once('/'))
            .and_then(|(n, _)| n.parse::<usize>().ok())
        {
            prepared = n;
        }
    }
    drop(reader);
    let status = child.wait()?;
    if let Some(err) = failure {
        return Err(err);
    }
    if !status.success() || prepared == 0 {
        return Err(io::Error::other("aquecimento incompleto"));
    }
    writeln!(
        log,
        "Shaders preparados {prepared}. Etapa offline encerrada."
    )
}
fn python(root: &Path, script: &str, pid: Option<u32>) -> io::Result<Option<std::process::Child>> {
    let local = std::env::var_os("LOCALAPPDATA").ok_or_else(|| io::Error::other("LOCALAPPDATA"))?;
    let exe = [
        "Python311",
        "Python312",
        "Python313",
        "Python314",
        "Python315",
    ]
    .iter()
    .map(|d| {
        Path::new(&local)
            .join("Programs/Python")
            .join(d)
            .join("python.exe")
    })
    .find(|p| p.is_file())
    .ok_or_else(|| io::Error::other("Monitor opcional sem Python"))?;
    let mut cmd = Command::new(exe);
    cmd.creation_flags(0x08000000)
        .args(["-I", "-B"])
        .arg(root.join(script));
    if let Some(n) = pid {
        cmd.arg(n.to_string());
    }
    let output = OpenOptions::new()
        .create(true)
        .append(true)
        .open(root.join("logs/analise.txt"))?;
    cmd.stdout(std::process::Stdio::null()).stderr(output);
    if pid.is_some() {
        return cmd.spawn().map(Some);
    } else if !cmd.status()?.success() {
        return Err(io::Error::other("Python"));
    }
    Ok(None)
}
fn main() -> io::Result<()> {
    std::env::set_current_dir(std::env::current_exe()?.parent().unwrap())?;
    fs::create_dir_all("logs")?;
    let mut log = File::create_new(format!(
        "logs/{}-{}-{}.log",
        if std::env::args().nth(1).as_deref() == Some("check") {
            "config"
        } else if std::env::args().any(|a| a == "aquecer") {
            "aquecer"
        } else {
            "hub"
        },
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_secs()
    ))?;
    if let Err(e) = run(&mut log) {
        writeln!(log, "Falha: {e}")?;
        return Err(e);
    }
    Ok(())
}
