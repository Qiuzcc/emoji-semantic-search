import os

import numpy as np
import onnxruntime as ort
from transformers import AutoTokenizer


class OnnxEncoder:
    def __init__(self, model_dir: str):
        model_dir = str(model_dir)
        self.tokenizer = AutoTokenizer.from_pretrained(model_dir)

        model_path = os.path.join(model_dir, "model_int8.onnx")
        if not os.path.exists(model_path):
            model_path = os.path.join(model_dir, "model.onnx")

        self.session = ort.InferenceSession(
            model_path, providers=["CPUExecutionProvider"]
        )
        self.input_names = {item.name for item in self.session.get_inputs()}
        output_shape = self.session.get_outputs()[0].shape
        self.dim = output_shape[-1] if isinstance(output_shape[-1], int) else 768

    def encode(
        self, texts: list[str], batch_size: int = 64, normalize: bool = True
    ) -> np.ndarray:
        vectors = []
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            encoded = self.tokenizer(
                batch,
                padding="max_length",
                truncation=True,
                max_length=128,
                return_tensors="np",
            )
            inputs = {
                name: encoded[name].astype(np.int64)
                for name in self.input_names
                if name in encoded
            }
            hidden = self.session.run(None, inputs)[0]
            cls = hidden[:, 0, :]
            if normalize:
                norm = np.linalg.norm(cls, axis=1, keepdims=True)
                cls = cls / np.clip(norm, 1e-12, None)
            vectors.append(cls.astype(np.float32))
        return np.vstack(vectors)

    def encode_documents(self, texts: list[str], batch_size: int = 64) -> np.ndarray:
        return self.encode(texts, batch_size=batch_size, normalize=True)

    def encode_query(self, text: str) -> np.ndarray:
        return self.encode([text])[0]
