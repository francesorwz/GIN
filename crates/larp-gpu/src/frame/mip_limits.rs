//! Adapted from @marquezinii's #1296. Publish only a multiplier, in quarters
//! of the title's per-frame allowance. The streaming thread applies it to
//! the eligibility check. Neither thread needs an address in the image.

use std::sync::atomic::{AtomicBool, AtomicU32, Ordering::Relaxed};
use std::time::{Duration, Instant};

const NATIVE: u32 = 4;
const HDD_MAX: u32 = 6;
const HDD_STALL: Duration = Duration::from_millis(125);
static HDD: AtomicBool = AtomicBool::new(false);
// Zero until the opt-in eligibility detour has actually been placed.
// This one number is the entire message. It publishes no other memory.
static QUARTERS: AtomicU32 = AtomicU32::new(0);

/// Called once, before the title starts.
pub fn enable(hdd: bool) {
    HDD.store(hdd, Relaxed);
    QUARTERS.store(NATIVE, Relaxed);
}

pub(super) struct Sample {
    at: Instant,
    target: Duration,
    slow: bool,
    allowance: u32,
    cooldown: Duration,
}

fn ceiling(frame: bool) -> u32 {
    let card = crate::cardmem::pressure_level();
    if HDD.load(Relaxed) && crate::ivy_stream::enabled() {
        if card != 0 { NATIVE }
        else if frame { crate::ivy_stream::admission() }
        else if crate::ivy_stream::backlog() { NATIVE }
        else { crate::ivy_stream::limit() }
    } else if pressure(card, crate::heaps::low_ram()) {
        NATIVE
    } else {
        16
    }
}

fn pressure(vram_level: u32, low_ram: bool) -> bool {
    vram_level > 0 || low_ram
}

pub(super) fn frame() {
    if QUARTERS.load(Relaxed) == 0 {
        return;
    }
    // Serialize origin samples and live cap changes with the pacing clock.
    let mut clock = super::clock();
    let target = clock.timer.as_ref().map_or(Duration::ZERO, |c| c.interval);
    let quarters = bounded(
        &mut clock.mip_sample,
        Instant::now(),
        target,
        ceiling(true),
        HDD.load(Relaxed),
    );
    QUARTERS.store(quarters, Relaxed);
}

#[cfg(test)]
fn sample_mode(
    previous: &mut Option<Sample>,
    at: Instant,
    target: Duration,
    pressure: bool,
    hdd: bool,
) -> u32 {
    bounded(previous, at, target, if pressure { NATIVE } else { 16 }, hdd)
}

fn bounded(
    previous: &mut Option<Sample>,
    at: Instant,
    target: Duration,
    cap: u32,
    hdd: bool,
) -> u32 {
    let old = previous.take();
    let current = previous.insert(Sample {
        at,
        target,
        slow: false,
        allowance: NATIVE,
        cooldown: Duration::ZERO,
    });
    let Some(old) = old else { return NATIVE };
    let elapsed = at.saturating_duration_since(old.at);
    let stall = if hdd { HDD_STALL } else { Duration::from_millis(250) };
    // Respect short-term stalls even if the 1 Hz memory sample was healthy.
    // Only the private HDD profiles use a bounded cap of five or six.
    if hdd && cap <= HDD_MAX {
        current.cooldown = if elapsed >= Duration::from_millis(100) {
            Duration::from_millis(500)
        } else {
            old.cooldown.saturating_sub(elapsed)
        };
    }
    if cap <= NATIVE || !current.cooldown.is_zero() || target.is_zero() || target != old.target || elapsed >= stall {
        return NATIVE;
    }
    // Nearest quarter absorbs pacing jitter and rounded periods (e.g.
    // 50,000 us at 16,667 us per frame is three frames).
    let period = target.as_nanos();
    let quarters = ((elapsed.as_nanos() * 4 + period / 2) / period).min(16) as u32;
    if quarters <= NATIVE {
        return NATIVE;
    }
    current.slow = true;
    // A slow frame may itself have been delayed by a disk read. Ramp up
    // one quarter at a time and avoid bursts after an extended stall.
    // Reductions and pressure resets take effect immediately.
    if old.slow {
        current.allowance = if hdd {
            quarters.min(old.allowance + 1).min(HDD_MAX).min(cap)
        } else {
            quarters
        };
    }
    current.allowance
}

/// A single eligibility decision uses the same scale for both counts.
#[derive(Clone, Copy)]
pub struct Scale(u32);

pub fn scale() -> Option<Scale> {
    let quarters = QUARTERS.load(Relaxed);
    if quarters <= NATIVE { return None; }
    let effective = quarters.min(ceiling(false));
    (effective > NATIVE).then_some(Scale(effective))
}

impl Scale {
    /// For the title's unsigned comparison, count >= floor(limit * q / 4)
    /// iff floor((4 * count + 3) / q) >= limit. Thus even an identical
    /// rewrite is observed by the title's own load. Keep the range starting
    /// at 2^16 native so every unbounded limit (loading uses 2^20) compares
    /// exactly as before, even at or above the sentinel.
    pub fn count(self, count: u32) -> u32 {
        if count >= 1 << 16 {
            count
        } else {
            (4 * count + 3) / self.0
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample(previous: &mut Option<Sample>, at: Instant, target: Duration, pressure: bool) -> u32 {
        sample_mode(previous, at, target, pressure, false)
    }

    #[test]
    fn hdd_ramps_without_bursts_and_resets_on_stalls_or_pressure() {
        let mut previous = None;
        let mut at = Instant::now();
        let mut step = |elapsed_ms, pressure| {
            at += Duration::from_millis(elapsed_ms);
            sample_mode(&mut previous, at, Duration::from_micros(33_333), pressure, true)
        };
        assert_eq!(step(0, false), 4);
        assert_eq!(step(83, false), 4);
        assert_eq!(step(83, false), 5);
        assert_eq!(step(83, false), 6);
        assert_eq!(step(124, false), 6);
        assert_eq!(step(125, false), 4);
        assert_eq!(step(83, false), 4);
        assert_eq!(step(83, false), 5);
        assert_eq!(step(83, true), 4);
        assert_eq!(step(83, false), 4);
        assert_eq!(step(83, false), 5);
        assert_eq!(step(33, false), 4);
    }

    #[test]
    fn ivy_hdd_recovers_gradually_and_cools_down_after_a_hitch() {
        let mut at = Instant::now();
        let mut prev = None;
        let mut step = |ms, cap| {
            at += Duration::from_millis(ms);
            bounded(&mut prev, at, Duration::from_micros(33_333), cap, true)
        };
        assert_eq!(step(0, 5), 4);
        assert_eq!(step(75, 5), 4);
        assert_eq!(step(75, 5), 5);
        assert_eq!(step(75, 5), 5);
        assert_eq!(step(75, 6), 6);
        assert_eq!(step(100, 6), 4);
        for _ in 0..7 { assert_eq!(step(75, 6), 4); }
        assert_eq!(step(75, 6), 5);
        assert_eq!(step(75, 4), 4);
        assert_eq!(step(75, 6), 4);
        assert_eq!(step(75, 6), 5);
        assert_eq!(step(33, 6), 4);
    }

    fn series(target_us: u64, intervals_us: &[u64]) -> Vec<u32> {
        let target = Duration::from_micros(target_us);
        let mut at = Instant::now();
        let mut previous = None;
        assert_eq!(sample(&mut previous, at, target, false), NATIVE);
        intervals_us
            .iter()
            .map(|&us| {
                at += Duration::from_micros(us);
                sample(&mut previous, at, target, false)
            })
            .collect()
    }

    #[test]
    fn steady_caps_and_small_jitter_stay_native() {
        for us in [33_333, 25_000, 16_667] {
            assert_eq!(series(us, &[us, us, us + 500, us + 500, us - 500]), [4; 5]);
        }
        assert_eq!(series(0, &[50_000; 3]), [4; 3]);
    }

    #[test]
    fn two_slow_frames_then_track_the_rate_until_recovery_or_pause() {
        assert_eq!(
            series(
                16_667,
                &[50_000, 16_667, 50_000, 50_000, 62_500, 100_000, 16_667]
            ),
            [4, 4, 4, 12, 15, 16, 4]
        );
        assert_eq!(
            series(
                16_667,
                &[249_999, 249_999, 250_000, 50_000, 500_000, 50_000, 50_000]
            ),
            [4, 16, 4, 4, 4, 4, 12]
        );
        assert_eq!(series(25_000, &[50_000; 2]), [4, 8]);
        assert_eq!(series(33_333, &[50_000; 2]), [4, 6]);
    }

    #[test]
    fn either_memory_pressure_disables_scaling() {
        assert!(!pressure(0, false));
        assert!(pressure(0, true));
        assert!(pressure(1, false));
        assert!(pressure(2, true));
    }

    #[test]
    fn title_rewrite_equal_to_the_previous_effective_limit_is_a_new_base() {
        let scale = Scale(12);
        let admitted = |count, native| scale.count(count) < native;
        assert!(!admitted(384, 128));
        assert!(admitted(384, 384));
        assert!(admitted(1151, 384));
        assert!(!admitted(1152, 384));
        assert!(!admitted(384, 128));
    }

    #[test]
    fn pressure_and_cap_changes_break_the_slow_streak() {
        let mut previous = None;
        let mut at = Instant::now();
        let mut step = |target_ms, pressure| {
            at += Duration::from_millis(50);
            sample(
                &mut previous,
                at,
                Duration::from_millis(target_ms),
                pressure,
            )
        };
        assert_eq!(step(25, false), 4);
        assert_eq!(step(25, false), 4);
        assert_eq!(step(25, false), 8);
        assert_eq!(step(25, true), 4);
        assert_eq!(step(25, false), 4);
        assert_eq!(step(25, false), 8);
        assert_eq!(step(20, false), 4);
        assert_eq!(step(20, false), 4);
        assert_eq!(step(20, false), 10);
    }

    #[test]
    fn transformed_counts_match_scaled_limits_at_each_boundary() {
        for q in 4..=16 {
            for limit in [
                0u32,
                1,
                3,
                127,
                128,
                512,
                1536,
                16383,
                1 << 16,
                1 << 20,
                u32::MAX,
            ] {
                let expected = if limit >= 1 << 16 {
                    limit
                } else {
                    limit * q / 4
                };
                for n in [
                    0,
                    expected.saturating_sub(1),
                    expected,
                    expected.saturating_add(1),
                    u32::MAX,
                ] {
                    assert_eq!(Scale(q).count(n) >= limit, n >= expected, "{q} {limit} {n}");
                }
            }
        }
    }
}
