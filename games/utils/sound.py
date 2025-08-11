import logging
import os
import pygame

class NoOpSound():
    def play(self, *args, **kwargs):
        return

def safe_load_sound(filename: str):
    try:
        return pygame.mixer.Sound(os.path.join("..", "soundfx", filename))
    except FileNotFoundError:
        logging.warning(f"Could not find sound {filename}")
        return NoOpSound()

