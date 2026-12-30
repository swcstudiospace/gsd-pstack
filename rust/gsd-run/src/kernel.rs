//! The run decision rules, one-to-one with the proven Rattle kernel in `rattle/kernel`
//! (`specs/Lib.antt` is the specification). `tests/test_kernel_parity.py` checks this module, the
//! kernel binary and `runner.py` against each other on every move and every verdict shape.

/// A run state, in the order of the kernel's request codes `0`..`6`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum State {
    Selected,
    Running,
    Verifying,
    ParkedHitl,
    Done,
    Blocked,
    Failed,
}

impl State {
    pub const ALL: [State; 7] = [
        State::Selected,
        State::Running,
        State::Verifying,
        State::ParkedHitl,
        State::Done,
        State::Blocked,
        State::Failed,
    ];

    pub const fn name(self) -> &'static str {
        match self {
            State::Selected => "selected",
            State::Running => "running",
            State::Verifying => "verifying",
            State::ParkedHitl => "parked-hitl",
            State::Done => "done",
            State::Blocked => "blocked",
            State::Failed => "failed",
        }
    }

    pub fn parse(name: &str) -> Option<State> {
        State::ALL.into_iter().find(|state| state.name() == name)
    }

    /// The moves out of this state, in runner.py's order (it shows in refusal messages).
    pub const fn next(self) -> &'static [State] {
        use State::*;
        match self {
            Selected => &[Running, Blocked, Failed, ParkedHitl],
            Running => &[Verifying, Blocked, Failed, ParkedHitl],
            Verifying => &[Done, Running, Blocked, Failed],
            ParkedHitl => &[Running, Blocked, Failed],
            Done | Blocked | Failed => &[],
        }
    }

    pub const fn terminal(self) -> bool {
        matches!(self, State::Done | State::Blocked | State::Failed)
    }

    pub fn allows(self, target: State) -> bool {
        self.next().contains(&target)
    }

    /// The exit code a successful move to this state reports.
    pub const fn exit_code(self) -> u8 {
        match self {
            State::Done => 4,
            State::Blocked | State::ParkedHitl => 3,
            _ => 0,
        }
    }
}

/// What one check's evidence amounts to.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Evidence {
    CommandPassed,
    CommandFailed,
    ArtefactPresent,
    ArtefactMissing,
    /// No evidence object, or it names both or neither of a command and an artefact.
    Invalid,
}

impl Evidence {
    pub const ALL: [Evidence; 5] = [
        Evidence::CommandPassed,
        Evidence::CommandFailed,
        Evidence::ArtefactPresent,
        Evidence::ArtefactMissing,
        Evidence::Invalid,
    ];

    pub const fn holds(self) -> bool {
        matches!(self, Evidence::CommandPassed | Evidence::ArtefactPresent)
    }

    pub const fn code(self) -> u8 {
        match self {
            Evidence::CommandPassed => b'c',
            Evidence::CommandFailed => b'f',
            Evidence::ArtefactPresent => b'a',
            Evidence::ArtefactMissing => b'm',
            Evidence::Invalid => b'i',
        }
    }
}

/// The facts of a completion verdict.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Facts {
    /// Its leg is one the tool declares.
    pub declared: bool,
    /// Its result is `pass`.
    pub passed: bool,
    /// One entry per check: whether it has a name, and its evidence.
    pub checks: Vec<(bool, Evidence)>,
}

impl Facts {
    pub fn stands(&self) -> bool {
        self.declared
            && self.passed
            && !self.checks.is_empty()
            && self
                .checks
                .iter()
                .all(|&(named, evidence)| named && evidence.holds())
    }
}

/// Whether the move is made: allowed by the table, and `done` only with a verdict that stands.
pub fn decide(source: State, target: State, facts: &Facts) -> bool {
    source.allows(target) && (target != State::Done || facts.stands())
}

/// The request line the Rattle kernel reads for the same question (without the newline).
pub fn request_line(source: State, target: State, facts: &Facts) -> Vec<u8> {
    let flag = |b: bool| if b { b'1' } else { b'0' };
    let mut line = vec![
        b'0' + source as u8,
        b'0' + target as u8,
        flag(facts.declared),
        flag(facts.passed),
    ];
    for &(named, evidence) in &facts.checks {
        line.extend([flag(named), evidence.code()]);
    }
    line
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn done_is_reached_only_from_verifying_with_a_standing_verdict() {
        let standing = Facts {
            declared: true,
            passed: true,
            checks: vec![(true, Evidence::CommandPassed)],
        };
        for source in State::ALL {
            assert_eq!(
                decide(source, State::Done, &standing),
                source == State::Verifying,
                "{source:?}"
            );
            assert!(
                !decide(source, State::Done, &Facts::default()),
                "{source:?}"
            );
        }
    }

    #[test]
    fn finished_runs_never_move() {
        for source in State::ALL.into_iter().filter(|s| s.terminal()) {
            for target in State::ALL {
                assert!(!source.allows(target), "{source:?} -> {target:?}");
            }
        }
    }

    #[test]
    fn every_check_must_hold() {
        for evidence in Evidence::ALL {
            let facts = Facts {
                declared: true,
                passed: true,
                checks: vec![(true, Evidence::CommandPassed), (true, evidence)],
            };
            assert_eq!(facts.stands(), evidence.holds(), "{evidence:?}");
        }
    }
}
