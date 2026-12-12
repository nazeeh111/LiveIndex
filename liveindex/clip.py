"""Opt-in CLIP on the CPU. Uses a separate space from the text encoder."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from ._assets import model_files

REPO = "Xenova/clip-vit-base-patch32"
REVISION = "6ef1ebc8b0766a7a8d11b146462c99cdf74dd22d"
FILES = {
    "tokenizer.json": "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd",
    "onnx/text_model_quantized.onnx": "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
    "onnx/vision_model_quantized.onnx": "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
}


def provision(directory, *, download=False):
    return model_files(directory, REPO, REVISION, FILES, download=download)


class Clip:
    """One normalized embedding per entire letterboxed page. No OCR content in this path."""

    dimensions = 512
    fingerprint = f"clip/{REVISION}/int8-padded-v1"

    def __init__(self, directory):
        self.manifest = provision(directory)
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise RuntimeError("Install the neural and documents extras to use CLIP") from exc
        directory = Path(directory)
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=77)
        config = ort.SessionOptions()
        config.intra_op_num_threads = 1
        config.inter_op_num_threads = 1
        self.language = ort.InferenceSession(
            str(directory / "text_model_quantized.onnx"), config, providers=["CPUExecutionProvider"]
        )
        self.pixels = ort.InferenceSession(
            str(directory / "vision_model_quantized.onnx"),
            config,
            providers=["CPUExecutionProvider"],
        )

    def text(self, query):
        tokens = self.tokenizer.encode(query)
        inputs = {
            "input_ids": [tokens.ids],
            "attention_mask": [tokens.attention_mask],
            "token_type_ids": [tokens.type_ids],
        }
        args = {
            item.name: np.asarray(inputs[item.name], dtype=np.int64)
            for item in self.language.get_inputs()
        }
        return self.language.run(["text_embeds"], args)[0][0]

    def image(self, image):
        from PIL import Image, ImageOps

        background = (123, 117, 104)
        page = ImageOps.pad(image, (224, 224), method=Image.Resampling.BICUBIC, color=background)
        mean = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
        std = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)
        rgb = (np.asarray(page, dtype=np.float32) / 255 - mean) / std
        pixels = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None])
        return self.pixels.run(["image_embeds"], {"pixel_values": pixels})[0][0]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Stage two CLIP encoders and tokenizer for offline use"
    )
    parser.add_argument("directory", type=Path)
    print(json.dumps(provision(parser.parse_args().directory, download=True), indent=2))
