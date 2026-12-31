"""Decide which sentiment labels to send to a reviewer."""

# Sample outputs from a sentiment classifier, paired with the original review.
reviews = [
    ("Best purchase of my life, life-changing!", "positive", "high"),
    ("It's fine I guess.", "neutral", "medium"),
    ("Yeah right, this thing is 'amazing'.", "negative", "low"),
]

if __name__ == "__main__":
    accepted = 0
    for text, label, confidence in reviews:
        if confidence == "high":
            accepted += 1
            print(f"Accept {label} ({confidence}) — {text}")
        else:
            print(f"Review {label} ({confidence}) — {text}")

    print(
        f"Accepted {accepted} of {len(reviews)}. Sent {len(reviews) - accepted} for review."
    )
