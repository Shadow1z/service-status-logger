# Industry Notes

Practical takeaways from building this project.

## Config and secret hygiene

- Commit an example config with placeholder values. Git-ignore the real one.
- Ignore generated data too (`*.db`, `*.html`). It can reveal hostnames and outage history.
- Validate config at load time and name the exact field that is wrong. A bad file should stop the run before any work starts.
- Store as little as possible. This tool keeps the service name, not the URL.
- Credentials belong in environment variables or a secret store, not in a config file that might be committed.

## Modular decoupling

- Each module has one job: load config, probe, store, report, wire together.
- Pass plain data between modules (dataclasses and dicts) so they don't depend on each other's internals.
- Only the CLI knows about all the others. Everything else can be tested without it.
- Keep failure handling at the boundary. `probe` turns every exception into a result, so callers never need a try/except around a check.

## UTC logging

- Store timestamps in UTC as ISO 8601 strings with an explicit offset. They sort correctly as text, which keeps window queries simple.
- Convert to local time only when displaying.
- Use a monotonic clock for durations. Wall-clock time can jump.
- Label report output as UTC so readers in other time zones don't guess.

## Automated testing and CI

- Test the failure paths (timeouts, refused connections, bad config) as carefully as the success path. They are the reason the tool exists.
- Use local sockets and temporary databases instead of the real network.
- Run the tests on every push and pull request. A short workflow is enough: check out, install, run pytest.
- Keep the test dependency list separate from runtime dependencies.

## MIT licensing

- MIT is short and permissive. Others can use, modify and redistribute the code if they keep the copyright notice.
- It comes with no warranty, which suits a small personal tool.
- Put the license text in a `LICENSE` file at the repository root so tools and people can find it.
- Check dependency licenses before adding them. This project avoids the question by using only the standard library at runtime.
