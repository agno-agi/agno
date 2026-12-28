"""Inspect the camera tools available to an agent without opening the webcam."""

from argparse import ArgumentParser

if __name__ == "__main__":
    from agno.tools.opencv import OpenCVTools

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow", choices=["image", "video", "both", "none"], default="image"
    )
    parser.add_argument(
        "--preview", action="store_true", help="Configure preview for a future capture."
    )
    args = parser.parse_args()

    tools = OpenCVTools(
        enable_capture_image=args.allow in {"image", "both"},
        enable_capture_video=args.allow in {"video", "both"},
        show_preview=args.preview,
    )
    print("Preview configured:", tools.show_preview)
    print("Registered tools:", ", ".join(tools.get_functions()) or "none")
    print("No camera was opened.")
