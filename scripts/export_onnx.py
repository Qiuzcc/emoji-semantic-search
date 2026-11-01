#!/usr/bin/env python3
"""Export gte-base-zh to ONNX and apply dynamic INT8 quantization.

The upstream model (thenlper/gte-base-zh, Alibaba DAMO Academy) is MIT
licensed; the quantized weights stay under that license, see
docs/DATA_SOURCES.md.
"""

import argparse
from pathlib import Path

import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from transformers import AutoModel, AutoTokenizer

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "thenlper/gte-base-zh"
DEFAULT_OUTPUT = ROOT / "models" / "gte-base-zh-int8"


class BertOnnxWrapper(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, input_ids, attention_mask, token_type_ids=None):
        outputs = self.model(
            input_ids=input_ids,
            attention_mask=attention_mask,
            token_type_ids=token_type_ids,
        )
        return outputs.last_hidden_state


MAX_LENGTH = 128


def export_fp32(model_name: str, output_dir: Path) -> Path:
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    # gte-base-zh ships with torch_dtype=float16 in config.json; exporting that
    # graph yields fp16 constants that dynamic quantization cannot handle.
    base_model = AutoModel.from_pretrained(
        model_name, dtype=torch.float32).eval()
    model = BertOnnxWrapper(base_model)

    dummy = tokenizer(
        ["测试文本", "另一段文本"],
        padding="max_length",
        truncation=True,
        max_length=MAX_LENGTH,
        return_tensors="pt",
    )
    input_names = ["input_ids", "attention_mask"]
    args = [dummy["input_ids"], dummy["attention_mask"]]
    dynamic_axes = {
        "input_ids": {0: "batch", 1: "sequence"},
        "attention_mask": {0: "batch", 1: "sequence"},
        "last_hidden_state": {0: "batch", 1: "sequence"},
    }
    if "token_type_ids" in dummy:
        input_names.append("token_type_ids")
        args.append(dummy["token_type_ids"])
        dynamic_axes["token_type_ids"] = {0: "batch", 1: "sequence"}

    fp32_path = output_dir / "model.onnx"
    torch.onnx.export(
        model,
        tuple(args),
        str(fp32_path),
        input_names=input_names,
        output_names=["last_hidden_state"],
        dynamic_axes=dynamic_axes,
        opset_version=17,
        do_constant_folding=True,
        dynamo=False,
    )

    tokenizer.save_pretrained(output_dir)
    base_model.config.dtype = torch.float32
    if hasattr(base_model.config, "torch_dtype"):
        base_model.config.torch_dtype = torch.float32
    base_model.config.save_pretrained(output_dir)
    return fp32_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    fp32_path = export_fp32(args.model, output_dir)
    int8_path = output_dir / "model_int8.onnx"
    # per_channel is required: per-tensor scales collapse embedding cosine
    # similarity to ~0.66 on this model. QUInt8 keeps accuracy on CPU.
    quantize_dynamic(
        str(fp32_path),
        str(int8_path),
        weight_type=QuantType.QUInt8,
        per_channel=True,
    )

    fp32_mb = fp32_path.stat().st_size / 1024 / 1024
    int8_mb = int8_path.stat().st_size / 1024 / 1024
    print(f"fp32: {fp32_mb:.1f} MB -> int8: {int8_mb:.1f} MB")
    print(f"wrote {int8_path}")


if __name__ == "__main__":
    main()
