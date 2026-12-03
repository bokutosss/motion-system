class WordTranscriber:
    def __init__(self):
        self.word = ""
        self.text = ""
        self._candidate = None
        self._candidate_count = 0
        self._last_emitted = None

    def observe(self, label):
        if label is None:
            self.reset_sign()
            return None

        if label == self._candidate:
            self._candidate_count += 1
        else:
            self._candidate = label
            self._candidate_count = 1

        if self._candidate_count >= 2 and label != self._last_emitted:
            self.word += label
            self._last_emitted = label
            return label
        return None

    def reset_sign(self):
        self._candidate = None
        self._candidate_count = 0
        self._last_emitted = None

    def commit_word(self):
        if self.word:
            self.text = f"{self.text} {self.word}".strip()
            self.word = ""

    def backspace(self):
        if self.word:
            self.word = self.word[:-1]
        elif self.text:
            self.text = self.text[:-1]

    def clear(self):
        self.word = ""
        self.text = ""
