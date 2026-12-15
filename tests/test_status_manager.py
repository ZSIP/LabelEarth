from modules.status_manager import StatusManagerMixin


class _Label:
    def __init__(self):
        self.text = None

    def setText(self, text):
        self.text = text


class _StatTracker:
    def get_stats(self):
        return {"total": 3, "seen": 1, "modified": 2, "rejected": 0}


def test_progress_all_counts_loaded_images_not_stat_records():
    manager = object.__new__(StatusManagerMixin)
    manager.stat_tracker = _StatTracker()
    manager.mImgList = ["image-1.png", "image-2.png"]
    manager.progressAllLabel = _Label()
    manager.progressSeenLabel = _Label()
    manager.progressEditedLabel = _Label()
    manager.progressRejectedLabel = _Label()

    manager.updateProgressWidget()

    assert manager.progressAllLabel.text == "All: 2"
    assert manager.progressSeenLabel.text == "Seen: 1"
    assert manager.progressEditedLabel.text == "Edited: 2"
    assert manager.progressRejectedLabel.text == "Rejected: 0"
