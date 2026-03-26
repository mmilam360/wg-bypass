# Contributing

Contributions are welcome! Here's how to get started.

## Development Setup

1. Clone the repository
2. Run `./setup-and-test.sh` (or `setup-and-test.bat` on Windows)
3. Load the extension in Firefox via `about:debugging`

## Project Structure

- `extension/` - Firefox extension (Manifest V3, vanilla JS)
- `companion/` - Python companion script and installers
- `docs/` - Documentation

## Guidelines

- Keep the extension dependency-free (vanilla HTML/CSS/JS only)
- Python companion targets Python 3.8+ with minimal dependencies
- Test on Linux, macOS, and Windows when possible
- Follow existing code style

## Submitting Changes

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test manually with the extension loaded in Firefox
5. Submit a pull request with a clear description

## Reporting Issues

Please include:
- OS and version
- Firefox version
- Python version
- Contents of `companion/wg_bypass.log`
- Steps to reproduce the issue

## License

By contributing, you agree that your contributions will be licensed under the MIT License.
