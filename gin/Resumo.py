"""GIN 2. Analisa arquivos locais depois de fechar o jogo."""
from bisect import bisect_left, bisect_right
import csv
import datetime as dt
import html
import math
from pathlib import Path
import re
import statistics as st
import time

P = Path(__file__).resolve().parent
routes_by_key = {1: 'Rua inicial', 2: 'Ponte', 3: 'Cidade', 4: 'Alta velocidade',
                 5: 'Vegetação', 6: 'Transição', 14: 'Prisão e interiores'}
events_by_key = {7: 'Textura', 8: 'Veículo', 9: 'Colisão', 13: 'Travada'}
columns = ['FPS base', '≤34 ms %', 'P50', 'P95', 'P99', 'Máx.', 'Desenhos',
           'Tradução', 'Ativa local', 'Espera', 'Preparo', 'GPU espera', 'PSO']
def route_name(session, when, n):
    return routes_by_key[n]


empty = '—'
frame_re = re.compile(r'(?m)^(\d{4}-\d\d-\d\dT\S+Z)[^\n]*?\bIVYFRAME ((?:\d+ ){7,8}\d+)[ \t]*$')


def stats(rows):
    if not rows:
        return None
    d = sorted(x[1] for x in rows)
    total = sum(d)
    if not total:
        return None
    def pct(q):
        return d[math.ceil(len(d)*q)-1]/1000
    return [1e6*len(d)/total, 100*sum(v <= 34000 for v in d)/len(d),
            pct(.5), pct(.95), pct(.99), d[-1]/1000, st.median(x[2] for x in rows)] + [
            st.median(x[i] for x in rows)/1000 for i in range(3, 9)]


def parse(text):
    rows = []
    for m in frame_re.finditer(text):
        try:
            rows.append((dt.datetime.fromisoformat(m[1]).timestamp(), *map(int, m[2].split())))
        except (ValueError, OverflowError):
            continue
    return rows


def losses(text, rows):
    problems = []
    broken = text.count('IVYFRAME') - len(rows)
    if broken:
        problems.append(f'{broken} linhas inválidas')
    dropped = sum(map(int, re.findall(r'\[logging: dropped (\d+) events', text)))
    if dropped:
        problems.append(f'{dropped} eventos de log perdidos')
    if not rows:
        problems.append('sem quadros')
    elif any(len(row) != 10 for row in rows):
        problems.append('sem sequência')
    else:
        prev = missing = reordered = 0
        for row in rows:
            seq = row[-1]
            missing += max(0, seq-prev-1)
            reordered += int(seq <= prev)
            prev = max(prev, seq)
        totals = re.findall(r'(?m)\bIVYTOTAL ([0-9]{1,20})[ \t]*$', text)
        if not totals:
            problems.append('total final ausente ou inválido')
        elif len(totals) != 1:
            problems.append('total final repetido')
        elif int(totals[0]) != prev:
            problems.append(f'total divergente ({prev}/{totals[0]})')
        if missing:
            problems.append(f'{missing} quadros ausentes')
        if reordered:
            problems.append(f'{reordered} repetições ou inversões')
    return problems


def segment(rows, start, stop):
    return [r for r in rows if start < r[0] <= stop]


def qualify(rows, start, marks):
    part = segment(rows, start, start+120)
    z = stats(part)
    elapsed = sum(r[1] for r in part)/1e6
    if (not z or part[0][0] > start+0.5 or part[-1][0] < start+119.5
            or not 119.5 <= elapsed <= 120.5
            or any(start <= m[0] < start+120 and m[1] == 0 for m in marks)
            or any(r[0] < p[0] or (len(r) == 10 and r[-1] != p[-1]+1)
                   for p, r in zip(part, part[1:]))):
        return z, 'Incompleto'
    if z[6] < 1000:
        return z, 'Verificar cena 3D'
    return z, 'Tempo atingido' if z[0] >= 30 and z[1] >= 95 else 'Abaixo'


def load_csv(file, delimiter=';'):
    if file and file.is_file():
        with file.open(encoding='utf-8-sig', errors='replace', newline='') as f:
            yield from csv.reader(f, delimiter=delimiter)


def samples(file):
    data = load_csv(file)
    next(data, None)
    for row in data:
        try:
            yield dt.datetime.fromisoformat(row[0]).timestamp(), row
        except (IndexError, ValueError, OverflowError, OSError):
            continue


def get_marks(file):
    marks = []
    for row in load_csv(file, ','):
        try:
            when, n = float(row[0]), int(row[1])
            elapsed = float(row[2]) if len(row) > 2 else None
            if not 0 <= n <= 14 or not 0 < when < 1e10 or (
                    elapsed is not None and not 0 < elapsed < 86400):
                raise ValueError
            marks.append((when, n, elapsed))
        except (ValueError, IndexError):
            return marks, ['marca inválida']
    return marks, []


def speed(start, stop, elapsed):
    delta = elapsed if elapsed is not None else stop-start
    if delta <= 0 or abs((stop-start)-delta) > .5:
        return delta, empty, 'Relógio divergente'
    deviation = 100*(60/delta-1)
    return delta, deviation, 'Dentro' if abs(deviation) <= 3+1e-9 else 'Revisar'


def resources(rows):
    def ag(i, fn=st.median):
        vals = [float(r[i]) for r in rows if len(r) > i and re.fullmatch(r'\d+(?:\.\d+)?', r[i])]
        return fn(vals) if vals else empty
    return [ag(1), ag(9), ag(2, max), ag(10, max), ag(4, min), ag(11), ag(13), ag(15, max)]


def thread_loads(file, marks):
    # Cada arquivo pode conter centenas de milhares de amostras. Leia uma única vez.
    starts = sorted(when for when, n, _ in marks if n in routes_by_key)
    if not starts:
        return {}
    runs = {t: {} for t in starts}
    for when, r in samples(file):
        i = bisect_right(starts, when)-1
        if i < 0 or when > starts[i]+120 or len(r) != 3:
            continue
        try:
            value = float(r[2])
        except ValueError:
            continue
        ends = runs[starts[i]]
        first, _, cpu, _ = ends.get(r[1], (when, when, value, value))
        ends[r[1]] = (first, when, cpu, value)
    result = {}
    for start, ends in runs.items():
        busy = sorted([((y-x)/(10*(b-a)), tid) for tid, (a, b, x, y) in ends.items()
                       if b-a >= 10 and y >= x], reverse=True)
        result[start] = ', '.join(f'{tid} ({pct:.0f}%)' for pct, tid in busy[:4]) or empty
    return result


def stalls(label, rows):
    slow = [x for x in rows if x[1] >= 100000]
    for bucket, part in [('100 a <250 ms', [x for x in slow if x[1] < 250000]),
                         ('≥250 ms', [x for x in slow if x[1] >= 250000])]:
        if part:
            yield [label, bucket, len(part), sum(x[1] for x in part)/1e6, *[
                100*sum(2*x[i] > x[1] for x in part)/len(part) for i in range(3, 9)]]


def pause_counts(part):
    return [sum(100000 <= r[1] < 250000 for r in part),
            sum(r[1] >= 250000 for r in part)]


def adjusted(baseline, new):
    """Compara tempos ponderados pela distribuição de desenhos da referência."""
    def profile(rows):
        out = {}
        for r in rows:
            out.setdefault(r[2]//500, []).append(r[1])
        return out
    old, test = profile(baseline), profile(new)
    common = [k for k in sorted(old.keys() & test.keys()) if min(len(old[k]), len(test[k])) >= 15]
    n, m = [sum(len(source[k]) for k in common) for source in (old, test)]
    coverage = [100*n/len(baseline), 100*m/len(new)]
    if min(coverage) < 80:
        return [*coverage, empty, empty, empty]
    def weighted(source):
        us = sum(len(old[k])*st.mean(source[k]) for k in common)
        return 1e6*n/us if us else 0
    a, b = weighted(old), weighted(test)
    return [*coverage, a, b, 100*(b/a-1) if a else empty]


def disk_data(rows):
    for j in (16, 19, 22):
        def col(i):
            return [float(r[i]) for r in rows if len(r) > i and re.fullmatch(r'\d+(?:\.\d+)?', r[i])]
        read, q, ms = col(j), col(j+1), col(j+2)
        yield st.median(read) if read else empty
        yield max(q, default=empty)
        yield max(ms, default=empty)


def freezes(label, scene, hardware, marks):
    """Exibe a amostra que cobre o fim do quadro, sem interpolar sensores."""
    times = [x[0] for x in hardware]
    starts = [when for when, n, _ in marks if n in routes_by_key]
    for row in sorted((r for r in scene if r[1] >= 250000), key=lambda r: -r[1])[:8]:
        t = row[0]
        i = bisect_left(times, t)
        ok = (0 < i < len(times) and 0 < times[i]-times[i-1] <= 6 and times[i-1] < t <= times[i])
        sample = hardware[i][1] if ok else []
        def metric(j):
            if j < len(sample) and re.fullmatch(r'\d+(?:\.\d+)?', sample[j]):
                return float(sample[j])
            return empty
        yield [label, dt.datetime.fromtimestamp(t).strftime('%Hh%Mmin%S'),
               'sim' if any(s < t <= s+120 for s in starts) else 'fora',
               row[1]/1000, row[2], row[3]/1000, row[7]/1000, row[8]/1000,
               times[i]-t if ok else empty, *[metric(j) for j in (4, 9, 14, 17, 20, 23)]]


def startup(text):
    """A fila é independente da etapa anterior de cópia dos arquivos no HD."""
    def match(fragment):
        return re.search(r'(?m)^(\d{4}-\d\d-\d\dT\S+Z)[^\n]*?pipelines: '+fragment+r'([^\n]*)', text)
    begin = match('graphics_no_depth startup preload mode ')
    drained = match('startup queue drained')
    cache = match('startup cache reuse')
    def field(line, key):
        value = line and re.search(r'\b'+key+r'=(\w+)', line[2])
        return value[1] if value else empty
    delay = empty
    if begin and drained:
        try:
            elapsed = (dt.datetime.fromisoformat(drained[1])-dt.datetime.fromisoformat(begin[1])).total_seconds()
            if elapsed >= 0:
                delay = elapsed
        except ValueError:
            pass
    return [field(begin, 'mode'), delay, field(cache, 'shader_hits'), field(cache, 'shader_misses'),
            field(drained, 'kept_preloaded'), field(drained, 'kept_compute'), field(drained, 'preload_ram_skipped')]


def texture_data(text):
    """Distingue configurações pedidas e medidas de uma sessão."""
    first = re.search(r'DLSS: first frame evaluated input=(\d+x\d+) output=(\d+x\d+)', text)
    applied = re.search(r'streamed memory: the native total pool stays \d+ MB; category target (\d+) MB', text)
    if applied:
        budget = applied[1]
    elif 'category budgets stay unchanged' in text:
        budget = 'nativas'
    else:
        budget = empty
    ages = [int(n) for n in re.findall(r'ivy: HDD mip ceiling[^\n]*?\boldest_ms=(\d{1,10})\b', text)]
    return [*(first.groups() if first else (empty, empty)), budget,
            len(ages) if ages else empty, sum(n > 1000 for n in ages) if ages else empty]


def ivy_data(text):
    """Leitura por sessão. Os contadores são cumulativos, salvo o pico da fila."""
    def option(key):
        value = re.search(r'(?m)^env '+key+r'=([01])[ \t]*$', text)
        return ('desligada', 'ligada')[int(value[1])] if value else empty

    limits = set()
    peaks = {}
    for line in re.findall(r'ivy: HDD mip ceiling\b([^\n]*)', text):
        for key, value in re.findall(r'\b(limit|held_frames|medium|large|oldest_ms)=(\d{1,10})(?=\s|$)', line):
            n = int(value)
            if key == 'limit':
                if 4 <= n <= 6:
                    limits.add(n)
            elif n < 2**32:
                peaks[key] = max(n, peaks.get(key, 0))
    levels = ' · '.join(f'{n}/4' for n in sorted(limits)) or empty
    stream = [option('IVY_STREAM'), levels, *[peaks.get(k, empty) for k in
              ('medium', 'large', 'held_frames', 'oldest_ms')]]

    # Dois contadores separados, gravados somente nas potências de dois.
    lower = {}
    for line in re.findall(r'Ivy grid: stride-12 SRV\b([^\n]*)', text):
        flag = re.search(r'\brecovered=(true|false)(?=\s|$)', line)
        value = re.search(r'\bn=(\d{1,20})(?=\s|$)', line)
        if flag and value:
            n = int(value[1])
            if 0 < n < 2**64 and n & (n-1) == 0:
                lower[flag[1]] = max(n, lower.get(flag[1], 0))
    grid = [option('IVY_GRID_FIX'), text.count('Ivy grid: independent 256 KiB prefix') or empty,
            text.count('Ivy grid: prefix retired') or empty,
            *[f'≥{lower[k]}' if k in lower else empty for k in ('true', 'false')]]
    return stream, grid


def table(header, rows):
    if not rows:
        return '<p class="none">Sem amostras.</p>'
    def fmt(v):
        return html.escape(f'{v:.2f}' if isinstance(v, float) else str(v))
    return ('<div><table><thead><tr>'+''.join('<th>'+fmt(c)+'</th>' for c in header)
            +'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+fmt(c)+'</td>' for c in row)
            +'</tr>' for row in rows)+'</tbody></table></div>')


def publish(tmp, dest):
    # Um leitor pode manter o relatório aberto no Windows por alguns instantes.
    for delay in (0.05, 0.10, 0.20, 0.40):
        try:
            return tmp.replace(dest)
        except PermissionError as error:
            if getattr(error, 'winerror', None) not in (5, 32):
                raise
            time.sleep(delay)
    return tmp.replace(dest)


def report():
    fg_sessions = []
    live_routes = []
    current = sorted((P/'logs').glob('hub-*.log'), key=lambda p: p.stat().st_mtime, reverse=True)
    sessions, routes, events, res, bands, configs, detail, sim, integrity = ([] for _ in range(9))
    counts, bands_per_run, comparison, delays = {}, [], {}, []
    baseline, street, common, volumes, hitches, memory, warm = [], [], [], [], [], [], []
    streams, grids, textures = [], [], []
    for log in current:
        prior = legacy = False
        key = None
        if not log.is_file():
            integrity.append([key, empty, 'referência indisponível', log.name])
            continue
        text = re.sub(r'\x1b\[[0-9;]*m', '', log.read_text(encoding='utf8', errors='replace'))
        def get(pattern):
            m = re.search(pattern, text)
            return m[1] if m else empty
        family = 'GIN2'
        code = get(r'(?m)^'+family+r' ([A-HRJKPQ][01]{9})$')
        if not legacy:
            stream, grid = ivy_data(text)
            variant = get(r'(?m)^GIN_TEXTURAS=(completo|stream720|imagem1080)$')
            if code != empty and variant != empty:
                code += ' · Texturas ' + variant
            if code != empty and text.startswith('GIN2 '):
                if 'GIN_QUALITY=leve' in text: code += ' · econômico'
                if 'env IVY_EARLY_BURST=1' in text: code += ' · antecipada'
                if 'env LARP_FRAME_GENERATION=off' in text: code += ' · sem FG'
            if code != empty and grid[0] == 'ligada':
                code += ' · grid'
        pid = get(r'(?m)^Processo (\d+)$')
        label = (key+' · ' if prior else '')+dt.datetime.fromtimestamp(
            log.stat().st_mtime).strftime('%d/%m %Hh%M')+' '+code
        frames = parse(text)
        def match(prefix):
            # Um PID pode se repetir. Procure a coleta iniciada mais perto do lançamento.
            epoch = log.stem.split('-')[-1]
            clock = float(epoch) if log.stem.count('-') == 2 and epoch.isdigit() else log.stat().st_mtime
            candidates = [f for f in log.parent.parent.glob(f'{prefix}-{pid}-*.csv')
                          if f.stem.split('-')[-1].isdigit()]
            if log.stem.count('-') == 2 and epoch.isdigit():
                candidates = [p for p in candidates if clock <= int(p.stem.split('-')[-1]) <= log.stat().st_mtime+2]
            return min(candidates, key=lambda p: abs(int(p.stem.split('-')[-1])-clock), default=None)
        marks, issues = get_marks(match('marcas'))
        if not legacy:
            issues += losses(text, frames)
        if code == empty or pid == empty:
            issues.append('perfil ou PID ausente')
        if 'Fim ExitStatus(ExitStatus(0))' not in text:
            issues.append('fim não confirmado')
        fg = get(r'(?m)^env LARP_FRAME_GENERATION=(\S+)$')
        samples_fg = re.findall(r'DLSS frame generation: running status=0x0 presented_each=(\d+)', text)
        paired = samples_fg.count('2')
        if fg == '2x' and not prior:
            if not paired or set(samples_fg)-{'1','2'}:
                issues.append('FG 2× não confirmado')
            attempts = re.findall(r'\bp2_reservations=(\d+)', text)
            fg_sessions.append([label, len(samples_fg), paired, samples_fg.count('1'),
                                get(r'GIN P2: object LOD .*?applied=([.0-9]+)'),
                                int(attempts[-1]) if attempts else empty])
        elif fg != 'off' or re.search(r'presented_each=(?:[2-9]|\d{2,})\b', text):
            issues.append('modo de FG divergente')
        if re.search(r'settings\s+menu:', text):
            issues.append('ajuste durante a sessão')
        if legacy:
            integrity_status = 'histórico sem sequência'
        else:
            integrity_status = 'sequência e total conferidos'
        integrity.append([label, len(frames), ', '.join(issues) or integrity_status, log.name])
        direct = 'env LARP_DEFER_LISTS=0' in text
        configs.append([label, get(r'recording threads: (\d+)'), get(r'recording threads: .*?async compute (\w+)'),
                        get(r'host queues: (.*?) \('), 'direta' if direct else get(r'deferred lists: list calls.*?threads=(\d+)'),
                        get(r'deferred lists: list calls.*?\bpriority="([^"]+)')])
        scene = [r for r in frames if r[2] >= 1000]
        whole = stats(scene)
        if whole:
            sessions.append([label, len(scene), *whole, sum(r[1] >= 250000 for r in scene)])
            delays.extend(stalls(label, scene))
            groups = {}
            for row in scene:
                key_draw = row[2]//1000
                pair = groups.setdefault(key_draw, [0, 0])
                pair[0] += 1
                pair[1] += row[1]
            by_draw = {k: (n, 1e6*n/total) for k, (n, total) in groups.items() if total}
            if prior:
                comparison[key] = by_draw
            else:
                bands_per_run.append((label, by_draw))
        hardware = list(samples(match('metricas')))
        loads = thread_loads(match('threads'), marks)
        if not legacy:
            streams.append([label, *stream])
            textures.append([label, *texture_data(text)])
            grids.append([label, *grid])
            warm.append([label, *startup(text), sum(r[8] > 0 for r in scene)])
            hitches.extend(freezes(label, scene, hardware, marks))
            budgets = [int(v) for v in re.findall(r'card memory summary .*?\bmin_headroom_mb=(\d+)', text)]
            pso = re.findall(r'dropped per frame: (\d+).*?(\d+) indirect executions', text)
            memory.append([label, min(budgets, default=empty), len(pso),
                           sum(int(x) > 0 for x, _ in pso) if pso else empty,
                           sum(int(y) > 0 for _, y in pso) if pso else empty,
                           text.count('buffer view: not on an element'),
                           text.count('unordered buffer view: the host would refuse')])
        res.append([label, *resources([r for _, r in hardware]),
                    len(re.findall(r'dropped per frame: [1-9]', text)), text.count('indirect execution: dropped')])
        timer = None
        for when, n, duration in marks:
            tm = dt.datetime.fromtimestamp(when).strftime('%Hh%Mmin%S')
            if n == 10:
                timer = when
            elif n in (11, 12):
                if timer is not None:
                    result = speed(timer, when, duration) if n == 11 else (empty, empty, 'Foco perdido')
                    z = stats(segment(frames, timer, when))
                    sim.append([label, tm, *result, z[0] if z else empty,
                                'monotônico' if duration is not None else 'sistema',
                                'revisar' if issues or prior else 'sem alertas'])
                timer = None
            elif n in routes_by_key:
                z, status = qualify(frames, when, marks)
                place = route_name(key, when, n)
                part = segment(frames, when, when+120)
                pauses = pause_counts(part)
                comparable = not issues and status in ('Tempo atingido', 'Abaixo')
                bad = sum(when <= x < when+120 and j in events_by_key for x, j, _ in marks)
                if not prior:
                    tally = counts.setdefault(code, dict.fromkeys(routes_by_key, 0))
                    if issues or bad:
                        status = 'Revisar'
                    elif status == 'Tempo atingido':
                        tally[n] += 1
                portion = [r for w, r in hardware if when <= w <= when+120]
                detail.append([label, place, tm, *resources(portion), loads[when]])
                if not prior:
                    volumes.append([label, place, tm, len(portion), *disk_data(portion)])
                routes.append([label, place, tm, status, bad, *(z or [empty]*len(columns)), *pauses])
                if not prior:
                    lost = next((w for w, keycode, _ in marks if keycode == 0 and when <= w < when+120), None)
                    active = [row for row in part if row[2] >= 1000 and (lost is None or row[0] < lost)]
                    if active:
                        perf = stats(active)
                        live_routes.append([label, place, tm, 'Perda de foco' if lost is not None else status,
                            sum(r[1] for r in active)/1e6, perf[0], perf[3], *pause_counts(active),
                            st.mean(r[5] for r in active)/1000, st.mean(r[7] for r in active)/1000])
                if place == 'Rua inicial' and z:
                    street.append([label, tm, 'completa' if comparable else 'revisar', bad,
                                   *pauses, z[4], z[5], z[0], z[1], z[6]])
            elif n in events_by_key:
                z = stats(segment(frames, when-2, when+2))
                events.append([label, tm, events_by_key[n], *(z or [empty]*len(columns))])
        if timer is not None:
            sim.append([label, empty, empty, empty, 'Sem fim', empty, empty, empty])
    for label, by_draw in bands_per_run:
        for k, (count, fps) in sorted(by_draw.items()):
            bands.append([label, k*1000, count, fps])
    resources_header = ['CPU %', 'GPU global %', 'RAM pico MiB', 'VRAM global pico MiB',
                        'RAM livre mín MiB', 'Leitura MiB/s', 'Fila discos', 'Leituras de paginação/s pico']
    route_title = ['Sessão', 'Rota', 'Hora', 'Resultado', 'Marcas']+columns+['100 a <250 ms', '≥250 ms']
    body = '''<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>GIN 2 · Desempenho</title>
<style>
html{color-scheme:dark}body{background:#0d1320;color:#eef3fc;font:15px/1.5 "Segoe UI",sans-serif;margin:3vw auto;padding:0 4vw;max-width:1500px}
h1{font-size:clamp(28px,4vw,44px);line-height:1.2;margin:12px 0}h2{margin:32px 0 8px;font-size:21px}
th,b,a{color:#72efce}div,.none,article{overflow:auto;background:#192537;padding:14px;border-radius:10px}
div{max-height:60vh;padding:0 10px}table{border-spacing:0;width:100%;font-variant-numeric:tabular-nums}
td,th{white-space:nowrap;padding:11px 10px;text-align:left;border-bottom:1px solid #303f55;background:#192537}
th{position:sticky;top:0;z-index:2}td:first-child,th:first-child{position:sticky;left:0}th:first-child{z-index:3}
tbody tr:hover td{background:#25415a}p{max-width:1000px;color:#cbd6e9}strong{color:#ffcd87}
section{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:12px;margin-bottom:22px}
article{color:#bbcce2}article b{font-size:30px;display:block;font-variant-numeric:tabular-nums}
summary{cursor:pointer;font-size:20px;font-weight:600;color:#adceff;margin-top:34px}
kbd{font-family:inherit;font-weight:bold;color:#fff}nav{float:right}a{margin-left:12px}
@media(max-width:680px){td:first-child,th:first-child{position:static}nav{float:none}}
</style><nav><a href="Guia.html">Guia</a><a href="Rotas.csv">Planilha de rotas</a></nav>
<b>IVY BRIDGE &nbsp; / &nbsp; GIN 2</b><h1>Direção na rua inicial</h1>'''
    if street:
        row = street[0]
        title = 'Primeira volta da sessão mais recente nesta rua'
        body += ('<p><strong>'+title+'</strong><br>'+html.escape(row[0])+' · início '+row[1]+' · coleta '+row[2]+'</p>')
        cards = [('100 a 249,99 ms', row[4]), ('250 ms ou mais', row[5]), ('Marcas manuais', row[3]),
                 ('P99 em ms', f'{row[6]:.1f}'), ('FPS base', f'{row[8]:.2f}')]
        body += '<section>'+''.join(f'<article>{k}<b>{v}</b></article>' for k, v in cards)+'</section>'
    else:
        body += '<p>Ainda sem amostras nesta rua.</p>'
    body += '''<p>Com o cenário já carregado, pressione <kbd>Ctrl + Alt + 1</kbd> e percorra a mesma rua por dois minutos. Mantenha a janela ativa até o sinal final. As pausas são medidas mesmo se você não usar atalhos.</p>
    <p>Para registrar problemas, segure <kbd>Ctrl + Alt</kbd> e pressione <kbd>7</kbd> para textura, <kbd>8</kbd> para veículo, <kbd>9</kbd> para colisão ou <kbd>T</kbd> para travada. <strong>Zero marcas manuais não garante que a cena ficou correta.</strong></p>'''
    def section(title, intro, head, lines):
        return '<h2>'+title+'</h2>'+('<p>'+intro+'</p>' if intro else '')+table(head, lines)
    body += section('Trechos 3D com a janela ativa',
        'Até 120 s ou a primeira perda de foco. Inclui quadros com pelo menos mil desenhos. Os FPS base excluem os quadros gerados. Trechos interrompidos servem apenas para diagnóstico.',
        ['Sessão','Percurso','Hora','Estado','3D s','FPS base','P95 ms','100 a <250 ms','≥250 ms','Espera de tradução média ms','Espera da GPU média ms'], live_routes)
    body += section('Frame Generation e texturas',
        'Amostras de estado do DLSS durante toda a sessão. A coluna 2× conta amostras com dois quadros apresentados. A última coluna conta reservas adicionais para texturas médias, inclusive tentativas sem sucesso.',
        ['Sessão','Amostras','2×','1×','LOD aplicado','Reservas GPU'], fg_sessions)
    body += section('Voltas na mesma rua',
        'Cada intervalo lento conta uma vez. O P99 é o tempo que cobre 99% dos quadros. Um valor menor indica maior regularidade.',
        ['Sessão', 'Hora', 'Coleta', 'Marcas', '100 a <250 ms', '≥250 ms', 'P99 ms', 'Máx. ms', 'FPS base', '≤34 ms %', 'Desenhos'], street)
    body += section('Eventos próximos de cada marca',
        'A janela inclui os dois segundos anteriores e posteriores à marca, quando disponíveis. Uma travada já pode ter passado ao apertar a tecla.',
        ['Sessão', 'Hora', 'Tipo']+columns, events)
    body += section('Piores pausas em cenas 3D',
        'Até oito quadros de pelo menos 250 ms por sessão, dentro ou fora de uma rota. Cada leitura de hardware cobre cerca de três segundos. A defasagem mostra quantos segundos depois do fim do quadro a amostra foi coletada. Coincidência de horários não prova a causa.',
        ['Sessão', 'Hora', 'Em rota', 'ms', 'Desenhos', 'Tradução ms', 'Espera GPU ms', 'PSO ms', 'Defasagem s', 'RAM livre MiB', 'GPU %', 'Páginas/s', 'Fila C', 'Fila D', 'Fila E'], hitches)
    body += section('Recursos por percurso', 'A GPU e a VRAM incluem todos os programas. As taxas são medianas, salvo indicação em contrário. A carga por thread é relativa a um processador lógico.',
        ['Sessão', 'Percurso', 'Hora']+resources_header+['Threads mais ocupadas'], detail)
    body += section('Discos por percurso',
        'As letras identificam volumes lógicos do computador. Os contadores por volume incluem outros programas. As colunas mostram a leitura mediana, o pico da fila média e a maior latência média de leitura de uma amostra. Traços indicam dados ausentes.',
        ['Sessão', 'Percurso', 'Hora', 'Amostras']+[f'{v} {x}' for v in 'CDE' for x in ('MiB/s', 'fila', 'ms')], volumes)
    body += section('Detalhe da imagem e carregamento de texturas',
        'Entrada e saída do primeiro quadro avaliado pelo DLSS. O alvo reduz as categorias quando fica abaixo da memória nativa de streaming. A última coluna conta janelas em que a fila teve algum pedido com mais de um segundo. O registro não identifica a textura visível.',
        ['Sessão', 'Entrada DLSS', 'Saída DLSS', 'Alvo das categorias (MiB)', 'Janelas', 'Pico acima de 1 s'], textures)
    body += section('Texturas enviadas para processamento na GPU',
        'Os tetos do HD são frações do limite original de leitura. A saída mostra os maiores totais registrados de blocos médios e grandes preparados para a GPU e de quadros mantidos no limite original por pressão na fila. A última coluna indica a maior espera observada na fila. Traços indicam dados ausentes.',
        ['Sessão', 'IVY_STREAM', 'Tetos do HD', 'Médios', 'Grandes', 'Quadros limitados', 'Espera máx. ms'], streams)
    body += section('Leitura de buffers de 12 bytes',
        'A opção IVY_GRID_FIX aparece como ligada quando o launcher a solicitou. As colunas de criação e retirada contam registros de cópias auxiliares. O log registra as tentativas de recuperação em potências de dois. Cada sinal ≥ indica um limite inferior. Traços indicam ausência de registro. Os contadores não identificam veículos específicos.',
        ['Sessão', 'IVY_GRID_FIX', 'Criações', 'Retiradas', 'Leituras recuperadas', 'Sem recuperação'], grids)
    body += section('Pré-carga de shaders e pipelines',
        'O intervalo começa quando o modo de pré-carga aparece no log e termina quando a fila inicial esvazia. Ele inclui trabalho em paralelo. Acertos indicam reutilização de shaders. A última coluna conta quadros 3D com espera por pipeline.',
        ['Sessão', 'Modo', 'Fila inicial s', 'Acertos', 'Faltas', 'Gráficos mantidos', 'Compute mantidos', 'Ignorados por RAM', 'Espera PSO'], warm)
    body += '<details><summary>Ver todas as rotas, o cronômetro e a integridade dos registros</summary>'
    body += section('Percursos de 120 segundos',
        'Com Ctrl + Alt, use 1 na rua inicial, 2 na ponte, 3 na cidade, 4 em alta velocidade, 5 na vegetação, 6 em transição ou I na prisão e em interiores. Tempos em ms. Os contadores são medianas e podem se sobrepor. A1 e A2 são sessões da primeira bancada.',
        route_title, routes)
    body += section('Passagens dentro da meta de tempo',
        'A meta é 30 FPS base com 95% dos quadros em até 34 ms, em três voltas por cenário com o mesmo perfil. Não entram voltas com perda de foco, registros incompletos ou eventos marcados. A qualidade visual, a física, as colisões e uma hora sem falha exigem verificação independente.',
        ['Perfil', *routes_by_key.values()], [[k, *v.values()] for k, v in counts.items()])
    body += section('Velocidade da simulação',
        'Pressione Ctrl + Alt + 0 duas vezes, com um intervalo de 60 segundos no cronômetro de uma missão. Evite pausas e cenas. Um desvio negativo indica que o cronômetro da missão avançou mais devagar que o relógio real. Repita para reduzir o erro manual e confira também o trajeto, a física e o áudio.',
        ['Sessão', 'Fim', 'Segundos reais', 'Desvio %', '±3%', 'FPS no intervalo', 'Relógio', 'Registro'], sim)
    body += section('Integridade dos registros',
        'A sequência começa em 1. A contagem de rotas novas exige o total final do jogo igual ao último número da sequência, sem lacunas, repetições ou avisos de descarte. As demais medições continuam disponíveis para análise.',
        ['Sessão', 'Quadros', 'Conferência', 'Arquivo'], integrity)
    body += '</details><details><summary>Ver memória, processamento e comparações das sessões</summary>'
    body += section('Cenas 3D', 'Apenas quadros com pelo menos mil desenhos. A mistura de cenas muda a média.',
        ['Sessão', 'Quadros']+columns+['≥250 ms'], sessions)
    body += section('Memória gráfica e descartes',
        'A margem corresponde ao menor espaço restante observado no orçamento de vídeo. PSO e indiretos contam resumos com descarte médio positivo. Os avisos de buffers são amostras do log e não identificam qual objeto falhou.',
        ['Sessão', 'Margem mín. MiB', 'Resumos', 'Sem PSO', 'Indiretos', 'Alinhamento', 'Acesso recusado'], memory)
    body += section('Onde os quadros lentos gastam tempo',
        'Em cada faixa de tempo de quadro, as porcentagens indicam em quantos quadros o contador excedeu metade do intervalo. As medições podem se sobrepor. Tradução inclui trabalho e espera. A coluna ativa local mede apenas tarefas executadas pela própria thread observada.',
        ['Sessão', 'Intervalo', 'Quadros', 'Tempo total s', 'Tradução %', 'Ativa local %', 'Espera %', 'Preparo %', 'GPU espera %', 'PSO %'], delays)
    body += section('Comparação por volume de desenhos',
        'Faixas de desenhos agrupadas por sessão local.',
        ['Sessão', 'Faixa inicial', 'Quadros', 'FPS'], bands)
    body += section('Recursos da sessão inteira', 'Inclui telas de carregamento. O uso de GPU, a VRAM e os discos abrangem todo o sistema.',
        ['Sessão']+resources_header+['Janelas com perdas PSO', 'Avisos indiretos'], res)
    body += section('Configuração observada', '',
        ['Sessão', 'Gravação', 'Async jogo', 'Fila host', 'Tradução', 'Prioridade'], configs)
    tmp = P/'Painel.tmp'
    tmp.write_text(body+'</details></html>', encoding='utf8')
    publish(tmp, P/'Painel.html')
    tmp = P/'Rotas.tmp'
    with tmp.open('w', encoding='utf-8-sig', newline='') as f:
        csv.writer(f, delimiter=';').writerows([route_title, *routes])
    publish(tmp, P/'Rotas.csv')


if __name__ == '__main__':
    report()
