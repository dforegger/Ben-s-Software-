import os
import pygame
import pymunk
import pymunk.pygame_util
import math

from utils.sound import safe_load_sound

pygame.init()
pygame.mixer.init()

VIRTUAL_WIDTH = 1200
VIRTUAL_HEIGHT = 800
TABLE_WIDTH = 1200
TABLE_HEIGHT = 678
BOTTOM_PANEL_HEIGHT = 80

PAUSE_HOLD_TIME = 6000
IMPULSE_MULTIPLIER = 200

# game window
virtual_surface = pygame.Surface((TABLE_WIDTH, TABLE_HEIGHT + BOTTOM_PANEL_HEIGHT))
screen = pygame.display.set_mode(
    (pygame.display.Info().current_w, pygame.display.Info().current_h),
    pygame.FULLSCREEN,
)
pygame.display.set_caption("Pool (Single Player)")

# pymunk space
space = pymunk.Space()
static_body = space.static_body
draw_options = pymunk.pygame_util.DrawOptions(screen)

# clock
clock = pygame.time.Clock()
FPS = 120

# For detecting long-press on Return (Enter)
return_key_hold_start = None
pause_triggered = False


class AimShot:
    # Effectively a Percentage
    MAX_POWER = 100

    # How much to move per second
    POWER_INCREMENT = MAX_POWER / 4
    ANGLE_INCREMENT = 360 / 4

    def __init__(self):
        self.angle = 0
        self.rotate_direction = 1
        self.rotating = False

        self.power = 0
        self.power_direction = 1
        self.charging = False

    def start_aiming(self):
        self.rotating = True
        self.rotate_direction *= -1

    def stop_aiming(self):
        self.rotating = False

    def increment_angle(self, delta_ms: int):
        self.angle += self.rotate_direction * self.ANGLE_INCREMENT * delta_ms / 1000
        self.angle %= 360

    def start_charging(self):
        self.charging = True
        self.power = 0

    def increment_charge(self, delta_ms: int):
        next_power = (
            self.power + self.POWER_INCREMENT * self.power_direction * delta_ms / 1000
        )
        if next_power >= self.MAX_POWER:
            next_power = self.MAX_POWER
            self.power_direction = -1
        elif next_power <= 0:
            next_power = 0
            self.power_direction = 1

        self.power = next_power


# game variables
lives = 3
stroke_count = 0
dia = 36
pocket_dia = 66
force = 0
max_force = 10000
game_running = True
cue_ball_potted = False
potted_balls = []
can_shoot = True
current_shot = None

# colours
BG = (50, 50, 50)
RED = (255, 0, 0)
WHITE = (255, 255, 255)
POWER_BAR_GREEN = pygame.Color(0, 255, 0)
POWER_BAR_YELLOW = pygame.Color(255, 255, 0)
POWER_BAR_RED = pygame.Color(255, 0, 0)


# fonts
FONT_SIZE = 30
LARGE_FONT_SIZE = 60
font = pygame.font.SysFont("Lato", FONT_SIZE)
large_font = pygame.font.SysFont("Lato", LARGE_FONT_SIZE)


# load images
def _load_image(filename: str):
    return pygame.image.load(os.path.join("..", "images", "pool", filename)).convert_alpha()


cue_image = _load_image("cue.png")
table_image = _load_image("table.png")
ball_images = []
for i in range(1, 16):
    # Until All Images are added, use ball_1
    ball_image = _load_image(f"ball_{i}.png")
    ball_images.append(ball_image)

ball_images.append(_load_image("cue_ball.png"))


# function for outputting text onto the screen
def draw_text(text, font, text_col, x, y):
    img = font.render(text, True, text_col)
    virtual_surface.blit(img, (x, y))


# function for creating balls
def create_ball(radius, pos):
    body = pymunk.Body()
    body.position = pos
    shape = pymunk.Circle(body, radius)
    shape.mass = 5
    shape.elasticity = 0.8
    # use pivot joint to add friction
    pivot = pymunk.PivotJoint(static_body, body, (0, 0), (0, 0))
    pivot.max_bias = 0  # disable joint correction
    pivot.max_force = 1000  # emulate linear friction

    space.add(body, shape, pivot)
    return shape


# setup game balls
balls : list[pymunk.Circle] = []
rows = 5
# potting balls
for col in range(5):
    for row in range(rows):
        pos = (250 + (col * (dia + 1)), 267 + (row * (dia + 1)) + (col * dia / 2))
        new_ball = create_ball(dia / 2, pos)
        balls.append(new_ball)
    rows -= 1
# cue ball
pos = (888, TABLE_HEIGHT / 2)
cue_ball = create_ball(dia / 2, pos)
balls.append(cue_ball)

# create six pockets on table
pockets = [(55, 63), (592, 48), (1134, 64), (55, 616), (592, 629), (1134, 616)]

# create pool table cushions
cushions = [
    [(88, 56), (109, 77), (555, 77), (564, 56)],
    [(621, 56), (630, 77), (1081, 77), (1102, 56)],
    [(89, 621), (110, 600), (556, 600), (564, 621)],
    [(622, 621), (630, 600), (1081, 600), (1102, 621)],
    [(56, 96), (77, 117), (77, 560), (56, 581)],
    [(1143, 96), (1122, 117), (1122, 560), (1143, 581)],
]


# function for creating cushions
def create_cushion(poly_dims):
    body = pymunk.Body(body_type=pymunk.Body.STATIC)
    body.position = (0, 0)
    shape = pymunk.Poly(body, poly_dims)
    shape.elasticity = 0.8

    space.add(body, shape)


for c in cushions:
    create_cushion(c)


# create pool cue
class Cue:
    def __init__(self, pos):
        self.original_image = cue_image
        self.angle = 0
        self.image = pygame.transform.rotate(self.original_image, self.angle)
        self.rect = self.image.get_rect()
        self.rect.center = pos

    def update(self, angle):
        self.angle = angle

    def draw(self, surface):
        self.image = pygame.transform.rotate(self.original_image, self.angle)
        surface.blit(
            self.image,
            (
                self.rect.centerx - self.image.get_width() / 2,
                self.rect.centery - self.image.get_height() / 2,
            ),
        )


cue = Cue(balls[-1].body.position)

def draw_power_bar(surface: pygame.Surface, power_pct: int, x, y, width = 150, height = 60):
    # TODO - make semi-transparent to not cover balls underneath
    power_color = POWER_BAR_GREEN if power_pct < 33 else POWER_BAR_YELLOW if power_pct < 66 else POWER_BAR_RED
    pygame.draw.rect(surface, power_color, (x, y, width * power_pct / 100, height))
    pygame.draw.rect(surface, WHITE, (x, y, width, height), 3)

# Sound effects
cue_hit_sound = safe_load_sound("baseballhit.wav")
pocket_sound = safe_load_sound("hittower.wav")
cue_ball_pocket_sound = safe_load_sound("splash.wav")

ambience_sound = safe_load_sound("ambience.wav")
ambience_sound.play(-1)

# game loop
run = True
while run:
    delta_ms = clock.tick(FPS)
    space.step(1 / FPS)

    # fill background
    virtual_surface.fill(BG)

    # draw pool table
    virtual_surface.blit(table_image, (0, 0))

    # check if any balls have been potted
    for i, ball in enumerate(balls):
        for pocket in pockets:
            ball_x_dist = abs(ball.body.position[0] - pocket[0])
            ball_y_dist = abs(ball.body.position[1] - pocket[1])
            ball_dist = math.sqrt((ball_x_dist**2) + (ball_y_dist**2))
            if ball_dist <= pocket_dia / 2:
                # check if the potted ball was the cue ball
                if i == len(balls) - 1:
                    cue_ball_pocket_sound.play()
                    lives -= 1
                    cue_ball_potted = True
                    ball.body.position = (-100, -100)
                    ball.body.velocity = (0.0, 0.0)
                else:
                    pocket_sound.play()
                    space.remove(ball.body)
                    balls.remove(ball)
                    potted_balls.append(ball_images[i])
                    ball_images.pop(i)

    # draw pool balls
    for i, ball in enumerate(balls):
        virtual_surface.blit(
            ball_images[i],
            (ball.body.position[0] - ball.radius, ball.body.position[1] - ball.radius),
        )

    # check if all the balls have stopped moving
    can_shoot = True
    for ball in balls:
        if int(ball.body.velocity[0]) != 0 or int(ball.body.velocity[1]) != 0:
            can_shoot = False
            current_shot = None

    if can_shoot and current_shot is None:
        current_shot = AimShot()

    if game_running == True:
        # draw pool cue
        if can_shoot == True:
            if cue_ball_potted == True:
                # reposition cue ball
                balls[-1].body.position = (888, TABLE_HEIGHT / 2)
                cue_ball_potted = False

            if current_shot.rotating:
                current_shot.increment_angle(delta_ms)

            cue.rect.center = balls[-1].body.position
            cue.update(current_shot.angle)
            cue.draw(virtual_surface)

            # power up pool cue
            if current_shot.charging == True:
                current_shot.increment_charge(delta_ms)
                draw_power_bar(virtual_surface, current_shot.power, balls[-1].body.position[0] - 30, balls[-1].body.position[1] + 30)

    # draw bottom panel
    pygame.draw.rect(
        virtual_surface, BG, (0, TABLE_HEIGHT, TABLE_WIDTH, BOTTOM_PANEL_HEIGHT)
    )
    draw_text("SHOTS: " + str(stroke_count), font, WHITE, TABLE_WIDTH - 150, TABLE_HEIGHT + 10)
    draw_text("LIVES: " + str(lives), font, WHITE, TABLE_WIDTH - 150, TABLE_HEIGHT + 10 + FONT_SIZE)

    # draw potted balls in bottom panel
    for i, ball in enumerate(potted_balls):
        virtual_surface.blit(ball, (10 + (i * 50), TABLE_HEIGHT + 10))

    # check for game over
    if lives <= 0:
        draw_text(
            "GAME OVER",
            large_font,
            WHITE,
            TABLE_WIDTH / 2 - 160,
            TABLE_HEIGHT / 2 - 100,
        )
        game_running = False

    # check if all balls are potted
    if len(balls) == 1:
        draw_text(
            "YOU WIN!", large_font, WHITE, TABLE_WIDTH / 2 - 160, TABLE_HEIGHT / 2 - 100
        )
        game_running = False

    # event handler
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            run = False
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_RETURN:
                if return_key_hold_start is None:
                    return_key_hold_start = pygame.time.get_ticks()
                if can_shoot:
                    current_shot.start_charging()
            elif event.key == pygame.K_SPACE and can_shoot:
                current_shot.start_aiming()
        elif event.type == pygame.KEYUP:
            if event.key == pygame.K_RETURN:
                # TODO - PauseDetector
                if pause_triggered:
                    pause_triggered = False
                else:
                    if return_key_hold_start is not None:
                        hold_duration = pygame.time.get_ticks() - return_key_hold_start
                        if hold_duration < PAUSE_HOLD_TIME and can_shoot:
                            cue_hit_sound.play()
                            x_impulse = (
                                math.cos(math.radians(current_shot.angle))
                                * IMPULSE_MULTIPLIER
                            )
                            y_impulse = (
                                math.sin(math.radians(current_shot.angle))
                                * IMPULSE_MULTIPLIER
                            )
                            balls[-1].body.apply_impulse_at_local_point(
                                (
                                    current_shot.power * -x_impulse,
                                    current_shot.power * y_impulse,
                                ),
                                (0, 0),
                            )
                            # TODO - Reset Shot?
                            current_shot = None
                            stroke_count += 1
                return_key_hold_start = None
            elif event.key == pygame.K_SPACE and current_shot:
                current_shot.stop_aiming()

    #   space.debug_draw(draw_options)
    scaled_surface = pygame.transform.scale(virtual_surface, screen.get_size())
    screen.blit(scaled_surface, (0, 0))
    pygame.display.update()

pygame.quit()
