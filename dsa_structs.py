from collections import deque

class ManualChangesQueue:
    """
    Queue implementation wrapping collections.deque to serialize 
    and process pending manual overrides in First-In, First-Out (FIFO) order.
    
    Complexity:
        - Enqueue: O(1)
        - Dequeue: O(1)
        - Size: O(1)
    """
    def __init__(self):
        self._queue = deque()

    def enqueue(self, change_data):
        """Adds a pending change payload to the back of the queue."""
        self._queue.append(change_data)

    def dequeue(self):
        """Removes and returns the oldest pending change from the front of the queue."""
        if self.is_empty():
            return None
        return self._queue.popleft()

    def is_empty(self):
        """Returns True if the queue is empty."""
        return len(self._queue) == 0

    def size(self):
        """Returns the number of elements in the queue."""
        return len(self._queue)
