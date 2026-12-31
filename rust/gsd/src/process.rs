//! Running another program as `subprocess.run` does, with a time limit.

use std::io::{self, Read};
use std::process::{Command, Output, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

/// Runs the command to its end, or kills it and gives nothing when `limit` passes first. As
/// `subprocess.run`, it waits for both pipes to close, not only for the process to end.
pub(crate) fn capture(command: &mut Command, limit: Duration) -> io::Result<Option<Output>> {
    let deadline = Instant::now() + limit;
    let mut child = command
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()?;
    let stdout = drain(child.stdout.take())?;
    let stderr = drain(child.stderr.take())?;
    let left = || deadline.saturating_duration_since(Instant::now());
    if let (Ok(stdout), Ok(stderr)) = (stdout.recv_timeout(left()), stderr.recv_timeout(left())) {
        loop {
            if let Some(status) = child.try_wait()? {
                return Ok(Some(Output {
                    status,
                    stdout: stdout?,
                    stderr: stderr?,
                }));
            }
            if left().is_zero() {
                break;
            }
            thread::sleep(Duration::from_millis(1));
        }
    }
    child.kill()?;
    child.wait()?;
    Ok(None)
}

/// Reads a pipe to its end on a thread of its own.
fn drain(
    pipe: Option<impl Read + Send + 'static>,
) -> io::Result<mpsc::Receiver<io::Result<Vec<u8>>>> {
    let (send, receive) = mpsc::channel();
    thread::Builder::new().spawn(move || {
        let mut data = Vec::new();
        let read = pipe.map_or(Ok(0), |mut pipe| pipe.read_to_end(&mut data));
        // Nothing is waiting any more once the command has run out of time.
        let _ = send.send(read.map(|_| data));
    })?;
    Ok(receive)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_command_that_outlasts_its_limit_is_killed() {
        let slow = capture(Command::new("sleep").arg("5"), Duration::from_millis(50));
        assert!(matches!(slow, Ok(None)));
        let quick = capture(Command::new("echo").arg("a"), Duration::from_secs(30));
        assert_eq!(
            quick.ok().flatten().map(|output| output.stdout),
            Some(b"a\n".to_vec())
        );
    }
}
