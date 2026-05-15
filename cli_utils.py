import argparse
from pathlib import Path
from urllib.parse import urlparse

REQUEST_TIMEOUT = 30
VALID_URL_SCHEMES = {"http", "https"}


def build_parser(description: str, url_help: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "url",
        nargs="?",
        help=url_help,
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        default=None,
        help="Directory where downloaded files should be saved.",
    )
    return parser


def validate_url(url: str, label: str = "URL") -> str:
    parsed_url = urlparse(url)
    if parsed_url.scheme not in VALID_URL_SCHEMES or not parsed_url.netloc:
        raise ValueError(f"{label} must be a valid HTTP or HTTPS URL.")
    return url


def resolve_source_url(
    cli_url: str | None,
    *,
    prompt_text: str,
    missing_message: str,
    label: str = "Source URL",
) -> str:
    if cli_url and cli_url.strip():
        return validate_url(cli_url.strip(), label)

    prompted_url = input(prompt_text).strip()
    if not prompted_url:
        raise ValueError(missing_message)

    return validate_url(prompted_url, label)


def resolve_output_directory(
    cli_output_dir: str | None,
    *,
    prompt_text: str = "Enter the output directory where you want to save the videos: ",
) -> Path:
    if cli_output_dir and cli_output_dir.strip():
        raw_output_dir = cli_output_dir.strip()
    else:
        raw_output_dir = input(prompt_text).strip()

    if not raw_output_dir:
        raise ValueError("An output directory is required.")

    output_dir = Path(raw_output_dir).expanduser()
    if not output_dir.exists():
        print(f"Output directory '{output_dir}' does not exist. Creating it...")
        output_dir.mkdir(parents=True, exist_ok=True)

    return output_dir


def exit_with_error(message: str, *, code: int = 1) -> None:
    print(f"Error: {message}")
    raise SystemExit(code)
