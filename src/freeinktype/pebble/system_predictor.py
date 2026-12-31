"""Distil a one-bit neural stroke predictor to a bounded context table.

The network sees pixels to the left, above and two rows above. A finite
receptive field lets us compile its answers once, like Neuron's decisions.
The residual bits always select the supervised pixel, even for rare contexts.
"""

import json
import sys

import torch
from torch import nn


def fit(counts):
    # The full dataset reduces to 2048 context histograms. A single CPU thread
    # avoids GPU synchronisation and makes repeated fits deterministic.
    torch.manual_seed(92)
    torch.set_num_threads(1)
    n = len(counts)
    bits = n.bit_length() - 1
    assert n == 1 << bits
    x = (((torch.arange(n)[:, None] >> torch.arange(bits)) & 1) * 2 - 1).float()
    bins = torch.tensor(counts, dtype=torch.float32) + 0.5
    zeros, ones = bins.unbind(dim=1)
    weights = bins.sum(dim=1)
    labels = zeros / weights
    network = nn.Sequential(
        nn.Linear(bits, 64), nn.SiLU(), nn.Linear(64, 64), nn.SiLU(), nn.Linear(64, 1)
    )
    opt = torch.optim.AdamW(network.parameters(), lr=0.017)
    steps = 720
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps)
    # Start by fitting common structure. Finish on true weighted log loss.
    for i in range(steps):
        opt.zero_grad(set_to_none=True)
        scale = weights.sqrt() if i < steps // 2 else weights
        z = network(x)[:, 0]
        loss = nn.functional.binary_cross_entropy_with_logits(
            z, labels, weight=scale, reduction="sum"
        )
        (loss / scale.sum()).backward()
        opt.step()
        schedule.step()
    with torch.no_grad():
        p = torch.sigmoid(network(x)[:, 0])
        compiled = (p * 256).round().clamp(1, 255)

        def score(prob):
            return float(
                -((zeros - 0.5) * prob.log2() + (ones - 0.5) * (1 - prob).log2()).sum() / 8
            )

        return {
            "prob": compiled.int().tolist(),
            "expected_bytes": round(score(compiled / 256)),
            "direct_histogram": round(score((labels * 256).round().clamp(1, 255) / 256)),
            "samples": int(weights.sum()) - n,
            "shape": [bits, 64, 64, 1],
        }


if __name__ == "__main__":
    print(json.dumps(fit(json.load(sys.stdin))))
