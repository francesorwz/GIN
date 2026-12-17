//! Private HDD profiles. Reuse the existing one-second sample without polling
//! DXGI on the render path. No effect on heap reclamation or resource lifetimes.
use std::sync::{
    OnceLock,
    atomic::{AtomicU32, Ordering::Relaxed},
};

// Only the optional allowance can be removed by this feedback. The native
// request order, decompressor count and urgent promotion policy are unchanged.
// 0 empty, 1 urgent, otherwise the first time at which the oldest
// pending request is 16 ms old. Re-evaluate once per frame, even if a
// blocked read prevents any new publication from the disk scheduler.
static DEADLINE: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
static ORIGIN: OnceLock<std::time::Instant> = OnceLock::new();
fn millis() -> u64 {
    ORIGIN
        .get_or_init(std::time::Instant::now)
        .elapsed()
        .as_millis() as u64
        + 2
}
fn deadline(waiting: usize, urgent: bool, age: u128, now: u64) -> u64 {
    if waiting == 0 {
        0
    } else if busy(waiting, urgent, age) {
        1
    } else {
        now + 16 - age as u64
    }
}
fn expired(end: u64, now: u64) -> bool {
    end != 0 && end <= now
}

static HELD: AtomicU32 = AtomicU32::new(0);
static PEAK: AtomicU32 = AtomicU32::new(0);

fn busy(waiting: usize, urgent: bool, age: u128) -> bool {
    waiting > 0 && (urgent || waiting >= 8 || age >= 16)
}

pub(crate) fn queue(waiting: usize, oldest: Option<std::time::Instant>, urgent: bool) {
    if !enabled() {
        return;
    }
    let age = oldest.map_or(0, |at| at.elapsed().as_millis());
    if age > PEAK.load(Relaxed) as u128 {
        PEAK.fetch_max(age.min(u32::MAX as u128) as u32, Relaxed);
    }
    DEADLINE.store(
        if waiting == 0 {
            0
        } else {
            deadline(waiting, urgent, age, millis())
        },
        Relaxed,
    );
}

pub(crate) fn backlog() -> bool {
    let end = DEADLINE.load(Relaxed);
    // Check pending deadlines between frames without timing empty or urgent queues.
    end == 1 || (end > 1 && expired(end, millis()))
}

pub(crate) fn admission() -> u32 {
    let end = DEADLINE.load(Relaxed);
    if end != 0 && expired(end, millis()) {
        HELD.fetch_add(1, Relaxed);
        4
    } else {
        limit()
    }
}

static LIMIT: AtomicU32 = AtomicU32::new(4);
static MEDIUM: AtomicU32 = AtomicU32::new(0);
static BASE: AtomicU32 = AtomicU32::new(0);
static TICKS: AtomicU32 = AtomicU32::new(0);

pub(crate) fn p2() -> bool {
    static P2: OnceLock<bool> = OnceLock::new();
    *P2.get_or_init(|| enabled() && std::env::var("IVY_P2").as_deref() == Ok("1"))
}

// Limits extra GPU work on data already read. Never raise the disk allowance.
// Each reservation covers one unpadded block of <64 KiB, even on allocation failure.
static CREDITS: AtomicU32 = AtomicU32::new(0);
static RESERVATIONS: AtomicU32 = AtomicU32::new(0);

fn credits(memory: Option<(u64, u64)>, video: Option<[u64; 4]>) -> u32 {
    let (Some((commit, ram)), Some([budget, used, shared, nonlocal])) = (memory, video) else {
        return 0;
    };
    if commit < 3 << 30 || ram < 512 << 20 || shared == 0 || nonlocal >= shared / 2
        || budget.saturating_sub(used) < 1536 << 20 {
        return 0;
    }
    if ram < 768 << 20 { 16 } else { 64 }
}

fn reserve(pool: &AtomicU32) -> bool {
    pool.fetch_update(Relaxed, Relaxed, |n| n.checked_sub(1)).is_ok()
}

pub(crate) fn medium_allowed() -> bool {
    if limit() > 4 { return true; }
    if p2() && reserve(&CREDITS) {
        RESERVATIONS.fetch_add(1, Relaxed);
        return true;
    }
    false
}

pub(crate) fn enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| std::env::var("IVY_STREAM").as_deref() == Ok("1"))
}

// Units of 1/4 the native title allowance. At moderate pressure only a
// single extra quarter may be admitted, never an increase to forced reads.
fn policy(last: u32, low: bool, memory: Option<(u64, u64)>, video: Option<[u64; 4]>) -> u32 {
    let (Some((commit, ram)), Some([budget, used, shared, nonlocal])) = (memory, video) else {
        return 4;
    };
    if commit < 3 << 30
        || budget.saturating_sub(used) < 1536 << 20
        || shared == 0
        || nonlocal >= shared / 2
    {
        return 4;
    }
    if !low && ram >= 2 << 30 {
        return 6;
    }
    if ram >= (if last > 4 { 1280 } else { 1408 }) << 20 {
        5
    } else {
        4
    }
}

pub(crate) fn tick(low: bool, memory: Option<(u64, u64)>, video: Option<[u64; 4]>) {
    if !enabled() {
        return;
    }
    let before = LIMIT.load(Relaxed);
    let limit = policy(before, low, memory, video);
    if p2() {
        CREDITS.store(if limit == 4 { credits(memory, video) } else { 0 }, Relaxed);
    }
    LIMIT.store(limit, Relaxed);
    if before != limit || TICKS.fetch_add(1, Relaxed) % 15 == 0 {
        tracing::info!(
            p2_reservations = RESERVATIONS.load(Relaxed),
            limit,
            held_frames = HELD.load(Relaxed),
            oldest_ms = PEAK.swap(0, Relaxed),
            medium = MEDIUM.load(Relaxed),
            large = BASE.load(Relaxed),
            "ivy: HDD mip ceiling (quarters), cumulative GPU detile pieces"
        );
    }
}
pub(crate) fn limit() -> u32 {
    LIMIT.load(Relaxed)
}
pub(crate) fn counted(medium: bool) {
    if enabled() {
        (if medium { &MEDIUM } else { &BASE }).fetch_add(1, Relaxed);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ivy_p2_gpu_does_not_expand_streaming() {
        let video = Some([7 << 30, 5 << 30, 8 << 30, 0]);
        for (free, count) in [(384,0), (511,0), (512,16), (767,16), (768,64), (1200,64)] {
            let memory = Some((4 << 30, free << 20));
            assert_eq!(policy(4, true, memory, video), 4);
            assert_eq!(credits(memory, video), count);
        }
        let normal = Some((4 << 30, 1 << 30));
        assert_eq!(credits(None, video), 0);
        assert_eq!(credits(normal, None), 0);
        assert_eq!(credits(Some((2 << 30, 1 << 30)), video), 0);
        for v in [[7 << 30, 6 << 30, 8 << 30, 0], [7 << 30, 5 << 30, 0, 0],
                  [7 << 30, 5 << 30, 8 << 30, 4 << 30]] {
            assert_eq!(credits(normal, Some(v)), 0);
        }
    }

    #[test]
    fn ivy_p2_quota_is_shared_by_threads() {
        let pool = AtomicU32::new(64);
        let used = AtomicU32::new(0);
        std::thread::scope(|s| {
            for _ in 0..8 {
                s.spawn(|| {
                    for _ in 0..64 {
                        if reserve(&pool) { used.fetch_add(1, Relaxed); }
                    }
                });
            }
        });
        assert_eq!(used.load(Relaxed), 64);
        assert_eq!(pool.load(Relaxed), 0);
    }
    #[test]
    fn deadline_without_a_new_queue_event() {
        let end = deadline(1, false, 3, 30);
        assert!(!expired(end, 42));
        assert!(expired(end, 43));
        assert!(!expired(deadline(0, true, 20, 30), 50));
        assert!(expired(deadline(1, true, 0, 30), 30));
    }

    #[test]
    fn back_pressure_preserves_native_reads() {
        assert!(!busy(0, true, 300));
        assert!(!busy(7, false, 15));
        assert!(busy(8, false, 0));
        assert!(busy(1, true, 0));
        assert!(busy(1, false, 16));
    }

    #[test]
    fn fallback_and_reserve() {
        let video = Some([7 << 30, 5 << 30, 8 << 30, 0]);
        let normal = Some((5 << 30, 4 << 30));
        assert_eq!(policy(4, false, None, video), 4);
        assert_eq!(policy(6, false, normal, None), 4);
        assert_eq!(
            policy(6, false, normal, Some([7 << 30, 6 << 30, 8 << 30, 0])),
            4
        );
        assert_eq!(
            policy(6, false, normal, Some([7 << 30, 5 << 30, 8 << 30, 4 << 30])),
            4
        );
        assert_eq!(policy(6, false, Some((2 << 30, 4 << 30)), video), 4);
        assert_eq!(policy(6, true, Some((4 << 30, 469 << 20)), video), 4);
        assert_eq!(policy(6, true, Some((4 << 30, 1166 << 20)), video), 4);
        assert_eq!(policy(4, true, Some((4 << 30, 1350 << 20)), video), 4);
        assert_eq!(policy(4, true, Some((4 << 30, 1450 << 20)), video), 5);
        assert_eq!(policy(5, true, Some((4 << 30, 1350 << 20)), video), 5);
        assert_eq!(policy(5, false, normal, video), 6);
    }
}
