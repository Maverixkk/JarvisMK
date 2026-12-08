"""LEARN MY VOICE — the training step (runs in its own Python, config/voice_training/env, never inside Jarvis).

Started by voice_train.learn() when you press "Learn my voice". Trains the speech model (Whisper, the same size
Jarvis already uses) on the lines you read: each clip + the exact words of the line. Uses LoRA (small extra
layers on top of the model, the standard way to teach Whisper one voice from a few hundred clips without making
it forget everything else), then merges them in and converts the result to the format Jarvis's speech engine
reads (CTranslate2). Same size as before = same speed.

It does NOT decide whether to use the result — Jarvis tests it on lines this never saw and only switches if it
hears you better.

Talks to Jarvis on stdout:  PROGRESS <0-100> <message>   /   RESULT <json>   /   ERROR <message>
"""
import argparse
import json
import math
import os
import random
import sys
import time
import wave


def say(kind, *parts):
    print(kind, *parts, flush=True)


def read_wav(path):
    import numpy as np
    with wave.open(path, "rb") as f:
        assert f.getframerate() == 16000 and f.getnchannels() == 1 and f.getsampwidth() == 2, "clip format"
        return np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float32) / 32768.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", required=True, help="json list of {clip, text} to train on")
    ap.add_argument("--base", required=True, help="Hugging Face model, e.g. openai/whisper-small.en")
    ap.add_argument("--out", required=True, help="folder for the converted model")
    ap.add_argument("--work", required=True, help="scratch folder")
    ap.add_argument("--epochs", type=int, default=5)
    ap.add_argument("--lr", type=float, default=5e-4)
    ap.add_argument("--rank", type=int, default=32)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--quantization", default="float16")
    ap.add_argument("--stop-file", default="")
    a = ap.parse_args()

    import numpy as np
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import WhisperForConditionalGeneration, WhisperProcessor, WhisperTokenizerFast

    torch.manual_seed(0)
    random.seed(0)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    if dev == "cpu":
        # On the processor, leave most of it to Jarvis: hogging every core made his "Jarvis?" check (and the
        # listening dot) lag for the whole training. A bit slower to train, but he stays responsive.
        torch.set_num_threads(max(1, (os.cpu_count() or 4) // 3))
    say("PROGRESS", 2, f"Loading the speech model ({'graphics card' if dev == 'cuda' else 'processor — slower'})")
    proc = WhisperProcessor.from_pretrained(a.base)
    tok_fast = WhisperTokenizerFast.from_pretrained(a.base)
    model = WhisperForConditionalGeneration.from_pretrained(a.base, torch_dtype=torch.float32)
    model.config.forced_decoder_ids = None
    model.generation_config.forced_decoder_ids = None
    start_id = model.config.decoder_start_token_id

    rows = json.loads(open(a.lines, encoding="utf-8").read())
    say("PROGRESS", 6, f"Reading {len(rows)} lines")
    data = []
    for r in rows:
        audio = read_wav(r["clip"])[: 30 * 16000]
        feats = proc.feature_extractor(audio, sampling_rate=16000, return_tensors="np").input_features[0]
        ids = proc.tokenizer(" " + r["text"].strip()).input_ids
        if ids and ids[0] == start_id:
            ids = ids[1:]                                  # the model adds the start token itself
        data.append((feats.astype(np.float16), ids))

    lora = LoraConfig(r=a.rank, lora_alpha=a.rank * 2, lora_dropout=0.05,
                      target_modules=["q_proj", "k_proj", "v_proj", "out_proj"], bias="none")
    model = get_peft_model(model, lora)
    model.to(dev)
    model.train()
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=a.lr, weight_decay=0.01)
    batch = a.batch if dev == "cuda" else 2
    steps_per_epoch = math.ceil(len(data) / batch)
    total = steps_per_epoch * a.epochs
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / max(1, total // 10)) * max(0.05, 1 - s / max(1, total)))
    use_amp = dev == "cuda"
    scaler = torch.amp.GradScaler("cuda") if use_amp else None
    step, t0 = 0, time.time()
    for ep in range(a.epochs):
        random.shuffle(data)
        for i in range(0, len(data), batch):
            if a.stop_file and os.path.exists(a.stop_file):
                say("ERROR", "stopped")
                return 2
            chunk = data[i:i + batch]
            x = torch.tensor(np.stack([c[0] for c in chunk]).astype(np.float32), device=dev)
            n = max(len(c[1]) for c in chunk)
            y = torch.full((len(chunk), n), -100, dtype=torch.long)
            for k, c in enumerate(chunk):
                y[k, :len(c[1])] = torch.tensor(c[1])
            y = y.to(dev)
            try:
                with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=use_amp):
                    loss = model(input_features=x, labels=y).loss
                if use_amp:
                    scaler.scale(loss).backward()
                    scaler.unscale_(opt)
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                    scaler.step(opt)
                    scaler.update()
                else:
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                    opt.step()
            except torch.cuda.OutOfMemoryError:
                say("ERROR", "The graphics card ran out of memory — close a game or anything heavy and try again.")
                return 3
            opt.zero_grad(set_to_none=True)
            sched.step()
            step += 1
            left = (time.time() - t0) / step * (total - step)
            say("PROGRESS", 8 + int(80 * step / total),
                f"Learning your voice — round {ep + 1} of {a.epochs} (about {max(1, round(left / 60))} min left)"
                f" · loss {loss.item():.3f}")

    say("PROGRESS", 90, "Putting it together")
    model = model.merge_and_unload()
    model.eval()
    merged = os.path.join(a.work, "merged")
    model.save_pretrained(merged, safe_serialization=True)
    proc.save_pretrained(merged)
    proc.feature_extractor.save_pretrained(merged)         # preprocessor_config.json (newer versions bundle it)
    tok_fast.save_pretrained(merged)                       # tokenizer.json (the speech engine needs it)
    for need in ("tokenizer.json", "preprocessor_config.json"):
        if not os.path.exists(os.path.join(merged, need)):
            raise RuntimeError(f"{need} wasn't written")

    say("PROGRESS", 94, "Converting it for Jarvis's speech engine")
    import ctranslate2
    conv = ctranslate2.converters.TransformersConverter(
        merged, copy_files=["tokenizer.json", "preprocessor_config.json"])
    conv.convert(a.out, quantization=a.quantization, force=True)
    say("PROGRESS", 100, "Trained")
    say("RESULT", json.dumps({"out": a.out, "lines": len(rows), "device": dev, "seconds": round(time.time() - t0)}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:                                  # one plain line for Jarvis to show
        import traceback
        traceback.print_exc()
        say("ERROR", f"{type(e).__name__}: {str(e)[:300]}")
        sys.exit(1)
