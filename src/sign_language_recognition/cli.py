import argparse


def _parse_source(value):
    try:
        return int(value)
    except ValueError:
        return value


def _load_dependencies():
    try:
        import mediapipe as mp
        import joblib
        from sklearn.ensemble import RandomForestClassifier
    except ImportError as exc:
        raise SystemExit(
            "Missing application dependencies. Install the project with: "
            "python -m pip install -e ."
        ) from exc
    return mp, joblib, RandomForestClassifier


def main():
    from .camera import collect_examples
    from .constants import DATA_PATH, FSL_ALPHABET, MODEL_PATH
    from .dataset import save_example
    from .model import train_model

    parser = argparse.ArgumentParser(
        description="Run the local FSL fingerspelling website"
    )
    parser.add_argument("--source", type=_parse_source, default=0,
                        help="webcam index or video file (default: 0)")
    collection = parser.add_mutually_exclusive_group()
    collection.add_argument("--collect", metavar="LETTER",
                            help="capture sequences for one letter A-Z")
    collection.add_argument("--collect-alphabet", action="store_true",
                            help="choose letters in the webcam window and collect A-Z")
    parser.add_argument("--train", action="store_true",
                        help="train the sign classifier from captured examples")
    parser.add_argument("--data", default=DATA_PATH,
                        help=f"CSV training data (default: {DATA_PATH})")
    parser.add_argument("--model", default=MODEL_PATH,
                        help=f"trained model file (default: {MODEL_PATH})")
    parser.add_argument("--min-confidence", type=float, default=0.65,
                        help="minimum prediction confidence (default: 0.65)")
    parser.add_argument("--host", default="127.0.0.1",
                        help="web server host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5000,
                        help="web server port (default: 5000)")
    parser.add_argument("--no-browser", action="store_true",
                        help="do not open the website automatically")
    args = parser.parse_args()

    if (args.collect or args.collect_alphabet) and args.train:
        parser.error("collection and --train cannot be used together")
    if not 0.0 <= args.min_confidence <= 1.0:
        parser.error("--min-confidence must be between 0 and 1")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.collect:
        args.collect = args.collect.strip().upper()
        if args.collect not in FSL_ALPHABET:
            parser.error("--collect must be one letter from A to Z")

    mp, joblib, classifier_type = _load_dependencies()
    if args.train:
        train_model(args.data, args.model, joblib, classifier_type)
    elif args.collect or args.collect_alphabet:
        collect_examples(args, mp, save_example)
    else:
        from .web import run_server

        run_server(args, mp, joblib, classifier_type)
