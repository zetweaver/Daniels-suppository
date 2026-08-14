import math
import queue
import random
import socket
import threading
import numpy as np

import pygame
from OpenGL.GL import *
from OpenGL.GLU import *
from pygame.locals import *

SERVER_HOST = '127.0.0.1'
SERVER_PORT = 5555

# Global Network State
my_role = None  # 'W' or 'B'
network_queue = queue.Queue()
sock = None

# Initial Board Setup Template
INITIAL_BOARD = [
    ['r', 'n', 'b', 'q', 'k', 'b', 'n', 'r'],
    ['p', 'p', 'p', 'p', 'p', 'p', 'p', 'p'],
    ['.', '.', '.', '.', '.', '.', '.', '.'],
    ['.', '.', '.', '.', '.', '.', '.', '.'],
    ['.', '.', '.', '.', '.', '.', '.', '.'],
    ['.', '.', '.', '.', '.', '.', '.', '.'],
    ['P', 'P', 'P', 'P', 'P', 'P', 'P', 'P'],
    ['R', 'N', 'B', 'Q', 'K', 'B', 'N', 'R'],
]

board_state = [row[:] for row in INITIAL_BOARD]

turn = 'W'
selected_sq = None
valid_moves = []
flying_objects = []
animating_piece = None

# Game State Flags & Cutscene Logic
game_over = False
winner = None
victory_type = None  # 'CHECKMATE' or 'STALEMATE'

victory_scene = None  # Stores state for the endgame celebration

# ---------------------------------------------------------
# TAUNT POOLS
# ---------------------------------------------------------
REPTILE_TAUNTS_NORMAL = [
    'Warm-bloods always break first...',
    'The Dragon Prime demands your skull!',
    'Sssss... another recruit for the spit!',
    'Your stinking armor is soft as butter!',
    'We shall build nests atop your ruins!',
    'Cold blood reigns supreme!',
]

REPTILE_TAUNTS_CAPTURE = [
    'DELICIOUS! Soft flesh yields to iron jaw!',
    'MMMM... TASTY HUMAN MORSEL CRUNCHED!',
    'SLURP! Down the gullet goes your finest knight!',
    'ANOTHER SCALED FEAST! YOUR MEAT IS TENDER!',
    'DEVOUR THEM ALL! Savor the warm blood!',
    'AHHH, RARE MEAT! That one tasted exquisite!',
]

HUMAN_TAUNTS_NORMAL = [
    'Back to the swamp, lizard!',
    'Your scales will make fine boots!',
    'Cold blood, cold steel!',
    'For the Empire! Down with the Wyrm!',
    "You're nothing but oversized target practice!",
]

HUMAN_TAUNTS_CAPTURE = [
    'HA! CHOPPED TO PIECES! Fine lizard boots for everyone!',
    'SLICED CLEAN THROUGH! Back to the pit, filth!',
    'ANOTHER BEAST SKINNED! Your dragon lord is next!',
    'CLEAVED IN HALF! Smell the roasted reptile!',
    'PERFECT HIT! Scraped right off my boots!',
]

current_taunt = 'Prepare for battle...'

camera_rot_y = 0.0
camera_pitch = 45.0

# ---------------------------------------------------------
# PROCEDURAL AUDIO SYNTHESIZER
# ---------------------------------------------------------
sound_move = None
sound_capture = None


def init_audio_effects():
    pygame.mixer.pre_init(44100, -16, 1, 512)
    sample_rate = 44100

    dur_move = 0.08
    t_move = np.linspace(0, dur_move, int(sample_rate * dur_move), False)
    wave_move = np.sin(2 * np.pi * 120 * t_move) * np.exp(-t_move * 40)
    audio_move = (wave_move * 32767).astype(np.int16)
    s_move = pygame.mixer.Sound(buffer=audio_move)

    dur_cap = 0.25
    t_cap = np.linspace(0, dur_cap, int(sample_rate * dur_cap), False)
    noise = np.random.uniform(-1, 1, len(t_cap))
    thump = np.sin(2 * np.pi * 80 * t_cap)
    wave_cap = (noise * 0.6 + thump * 0.4) * np.exp(-t_cap * 15)
    audio_cap = (wave_cap * 32767).astype(np.int16)
    s_cap = pygame.mixer.Sound(buffer=audio_cap)

    return s_move, s_cap


# ---------------------------------------------------------
# CHESS MOVE VALIDATION & KING THREAT ENGINE
# ---------------------------------------------------------


def is_same_team(p1, p2):
    if p1 == '.' or p2 == '.':
        return False
    return (p1.isupper() and p2.isupper()) or (p1.islower() and p2.islower())


def get_pseudo_legal_moves(b_state, r, c):
    piece = b_state[r][c]
    if piece == '.':
        return []

    p_type = piece.lower()
    is_white = piece.isupper()
    moves = []

    if p_type == 'p':
        direction = -1 if is_white else 1
        start_row = 6 if is_white else 1

        fr = r + direction
        if 0 <= fr < 8 and b_state[fr][c] == '.':
            moves.append((fr, c))
            fr2 = r + 2 * direction
            if r == start_row and b_state[fr2][c] == '.':
                moves.append((fr2, c))

        for dc in [-1, 1]:
            fc, fr = c + dc, r + direction
            if 0 <= fc < 8 and 0 <= fr < 8:
                target = b_state[fr][fc]
                if target != '.' and not is_same_team(piece, target):
                    moves.append((fr, fc))

    elif p_type == 'n':
        offsets = [
            (-2, -1), (-2, 1), (-1, -2), (-1, 2),
            (1, -2), (1, 2), (2, -1), (2, 1)
        ]
        for dr, dc in offsets:
            fr, fc = r + dr, c + dc
            if 0 <= fr < 8 and 0 <= fc < 8:
                target = b_state[fr][fc]
                if target == '.' or not is_same_team(piece, target):
                    moves.append((fr, fc))

    elif p_type == 'k':
        for dr in [-1, 0, 1]:
            for dc in [-1, 0, 1]:
                if dr == 0 and dc == 0:
                    continue
                fr, fc = r + dr, c + dc
                if 0 <= fr < 8 and 0 <= fc < 8:
                    target = b_state[fr][fc]
                    if target == '.' or not is_same_team(piece, target):
                        moves.append((fr, fc))

    else:
        directions = []
        if p_type in ['r', 'q']:
            directions.extend([(-1, 0), (1, 0), (0, -1), (0, 1)])
        if p_type in ['b', 'q']:
            directions.extend([(-1, -1), (-1, 1), (1, -1), (1, 1)])

        for dr, dc in directions:
            fr, fc = r + dr, c + dc
            while 0 <= fr < 8 and 0 <= fc < 8:
                target = b_state[fr][fc]
                if target == '.':
                    moves.append((fr, fc))
                elif not is_same_team(piece, target):
                    moves.append((fr, fc))
                    break
                else:
                    break
                fr += dr
                fc += dc

    return moves


def find_king(b_state, is_white):
    target_k = 'K' if is_white else 'k'
    for r in range(8):
        for c in range(8):
            if b_state[r][c] == target_k:
                return (r, c)
    return None


def is_square_attacked_by(b_state, target_r, target_c, attacker_is_white):
    for r in range(8):
        for c in range(8):
            p = b_state[r][c]
            if p == '.':
                continue
            if p.isupper() != attacker_is_white:
                continue

            p_type = p.lower()
            if p_type == 'p':
                direction = -1 if attacker_is_white else 1
                if r + direction == target_r and abs(c - target_c) == 1:
                    return True
            elif p_type == 'n':
                offsets = [
                    (-2, -1), (-2, 1), (-1, -2), (-1, 2),
                    (1, -2), (1, 2), (2, -1), (2, 1)
                ]
                for dr, dc in offsets:
                    if r + dr == target_r and c + dc == target_c:
                        return True
            elif p_type == 'k':
                if max(abs(r - target_r), abs(c - target_c)) == 1:
                    return True
            else:
                directions = []
                if p_type in ['r', 'q']:
                    directions.extend([(-1, 0), (1, 0), (0, -1), (0, 1)])
                if p_type in ['b', 'q']:
                    directions.extend([(-1, -1), (-1, 1), (1, -1), (1, 1)])
                for dr, dc in directions:
                    fr, fc = r + dr, c + dc
                    while 0 <= fr < 8 and 0 <= fc < 8:
                        if fr == target_r and fc == target_c:
                            return True
                        if b_state[fr][fc] != '.':
                            break
                        fr += dr
                        fc += dc
    return False


def is_king_in_check(b_state, is_white):
    k_pos = find_king(b_state, is_white)
    if not k_pos:
        return False
    return is_square_attacked_by(
        b_state, k_pos[0], k_pos[1], attacker_is_white=not is_white
    )


def get_legal_moves(r, c):
    piece = board_state[r][c]
    if piece == '.':
        return []

    is_white = piece.isupper()
    pseudo_moves = get_pseudo_legal_moves(board_state, r, c)
    legal_moves = []

    for tr, tc in pseudo_moves:
        temp_board = [row[:] for row in board_state]
        temp_board[tr][tc] = temp_board[r][c]
        temp_board[r][c] = '.'

        if not is_king_in_check(temp_board, is_white):
            legal_moves.append((tr, tc))

    return legal_moves


def has_any_legal_moves(is_white):
    for r in range(8):
        for c in range(8):
            p = board_state[r][c]
            if p != '.' and (p.isupper() == is_white):
                if len(get_legal_moves(r, c)) > 0:
                    return True
    return False


# ---------------------------------------------------------
# 3D PRIMITIVES & MESHES
# ---------------------------------------------------------


def draw_cube(x, y, z, sx, sy, sz, color):
    r, g, b = color
    glColor3f(r, g, b)
    glPushMatrix()
    glTranslatef(x, y + sy, z)
    glScalef(sx, sy, sz)

    vertices = [
        [1, -1, -1], [1, 1, -1], [-1, 1, -1], [-1, -1, -1],
        [1, -1, 1], [1, 1, 1], [-1, -1, 1], [-1, 1, 1]
    ]
    surfaces = [
        (0, 1, 2, 3), (3, 2, 7, 6), (6, 7, 5, 4),
        (4, 5, 1, 0), (1, 5, 7, 2), (4, 0, 3, 6)
    ]

    glBegin(GL_QUADS)
    for surface in surfaces:
        for vertex in surface:
            glVertex3fv(vertices[vertex])
    glEnd()
    glPopMatrix()


def draw_pyramid(x, y, z, sx, sy, sz, color):
    r, g, b = color
    glColor3f(r, g, b)
    glPushMatrix()
    glTranslatef(x, y, z)
    glScalef(sx, sy, sz)

    vertices = [[0, 1, 0], [-1, 0, 1], [1, 0, 1], [1, 0, -1], [-1, 0, -1]]
    faces = [(0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 1), (1, 4, 3, 2)]

    glBegin(GL_TRIANGLES)
    for face in faces[:4]:
        for v in face:
            glVertex3fv(vertices[v])
    glEnd()
    glBegin(GL_QUADS)
    for v in faces[4]:
        glVertex3fv(vertices[v])
    glEnd()
    glPopMatrix()


def draw_king_headless(x, y, z, is_white):
    """Renders the King body without the crown/head portion."""
    if is_white:
        base_color = (0.85, 0.88, 0.95)
        draw_cube(x, y, z, 0.35, 0.08, 0.35, base_color)
        draw_cube(x, y + 0.16, z, 0.28, 0.6, 0.28, base_color)
    else:
        base_color = (0.18, 0.12, 0.12)
        draw_cube(x, y, z, 0.35, 0.08, 0.35, base_color)
        draw_cube(x, y + 0.16, z, 0.3, 0.65, 0.3, base_color)


def draw_king_head_only(x, y, z, is_white):
    """Renders just the King's head/crown."""
    if is_white:
        gold_color = (0.9, 0.75, 0.2)
        draw_cube(x, y, z, 0.06, 0.2, 0.06, gold_color)
        draw_cube(x, y + 0.1, z, 0.16, 0.05, 0.06, gold_color)
    else:
        crimson_color = (0.7, 0.15, 0.15)
        eye_color = (1.0, 0.85, 0.0)
        draw_pyramid(x, y, z, 0.28, 0.45, 0.28, crimson_color)
        draw_cube(x, y - 0.16, z + 0.15, 0.08, 0.08, 0.08, eye_color)


def draw_faction_piece(x, y, z, p_code):
    is_white = p_code.isupper()
    p_type = p_code.lower()

    if is_white:
        base_color = (0.85, 0.88, 0.95)
        accent_color = (0.2, 0.4, 0.8)
        gold_color = (0.9, 0.75, 0.2)

        draw_cube(x, y, z, 0.35, 0.08, 0.35, base_color)

        if p_type == 'p':
            draw_cube(x, y + 0.16, z, 0.2, 0.25, 0.2, base_color)
            draw_cube(x, y + 0.66, z, 0.12, 0.12, 0.12, (0.6, 0.65, 0.75))
            draw_cube(x, y + 0.70, z + 0.1, 0.1, 0.03, 0.05, accent_color)
        elif p_type == 'r':
            draw_cube(x, y + 0.16, z, 0.28, 0.45, 0.28, base_color)
            draw_cube(x, y + 1.06, z, 0.32, 0.1, 0.32, accent_color)
        elif p_type == 'n':
            draw_cube(x, y + 0.16, z, 0.22, 0.3, 0.22, base_color)
            draw_cube(x, y + 0.76, z + 0.08, 0.18, 0.25, 0.28, base_color)
            draw_cube(x, y + 1.26, z + 0.12, 0.05, 0.05, 0.05, accent_color)
        elif p_type == 'b':
            draw_cube(x, y + 0.16, z, 0.22, 0.4, 0.22, base_color)
            draw_pyramid(x, y + 0.96, z, 0.18, 0.4, 0.18, accent_color)
        elif p_type == 'q':
            draw_cube(x, y + 0.16, z, 0.25, 0.55, 0.25, base_color)
            draw_pyramid(x, y + 1.26, z, 0.22, 0.3, 0.22, gold_color)
        elif p_type == 'k':
            draw_cube(x, y + 0.16, z, 0.28, 0.6, 0.28, base_color)
            draw_cube(x, y + 1.36, z, 0.06, 0.2, 0.06, gold_color)
            draw_cube(x, y + 1.46, z, 0.16, 0.05, 0.06, gold_color)

    else:
        base_color = (0.18, 0.12, 0.12)
        crimson_color = (0.7, 0.15, 0.15)
        eye_color = (1.0, 0.85, 0.0)

        draw_cube(x, y, z, 0.35, 0.08, 0.35, base_color)

        if p_type == 'p':
            draw_pyramid(x, y + 0.16, z, 0.22, 0.5, 0.22, base_color)
            draw_cube(x, y + 0.6, z + 0.1, 0.08, 0.04, 0.08, eye_color)
        elif p_type == 'r':
            draw_cube(x, y + 0.16, z, 0.28, 0.45, 0.28, base_color)
            draw_pyramid(x, y + 1.06, z, 0.26, 0.3, 0.26, crimson_color)
        elif p_type == 'n':
            draw_cube(x, y + 0.16, z, 0.22, 0.35, 0.22, base_color)
            draw_pyramid(x, y + 0.86, z + 0.1, 0.2, 0.4, 0.25, crimson_color)
            draw_pyramid(x, y + 1.26, z - 0.1, 0.08, 0.25, 0.08, eye_color)
        elif p_type == 'b':
            draw_cube(x, y + 0.16, z, 0.2, 0.45, 0.2, base_color)
            draw_pyramid(x, y + 1.06, z, 0.15, 0.5, 0.15, crimson_color)
        elif p_type == 'q':
            draw_cube(x, y + 0.16, z, 0.25, 0.6, 0.25, base_color)
            draw_pyramid(x, y + 1.36, z, 0.24, 0.4, 0.24, crimson_color)
            draw_cube(x, y + 1.2, z + 0.12, 0.06, 0.06, 0.06, eye_color)
        elif p_type == 'k':
            draw_cube(x, y + 0.16, z, 0.3, 0.65, 0.3, base_color)
            draw_pyramid(x, y + 1.46, z, 0.28, 0.45, 0.28, crimson_color)
            draw_cube(x, y + 1.3, z + 0.15, 0.08, 0.08, 0.08, eye_color)


def draw_silly_dancer(x, y, z, time_val, is_white):
    """Renders a silly dancing figure celebrating victory."""
    bounce = abs(math.sin(time_val * 8.0)) * 0.6
    arm_angle = math.sin(time_val * 12.0) * 0.8
    body_color = (0.9, 0.9, 0.9) if is_white else (0.2, 0.1, 0.1)
    hat_color = (0.2, 0.5, 1.0) if is_white else (0.8, 0.2, 0.2)

    glPushMatrix()
    glTranslatef(x, y + bounce, z)

    # Torso
    draw_cube(0, 0.2, 0, 0.2, 0.3, 0.2, body_color)
    # Head
    draw_cube(0, 0.8, 0, 0.15, 0.15, 0.15, hat_color)

    # Left Arm
    glPushMatrix()
    glTranslatef(-0.25, 0.4, 0)
    glRotatef(arm_angle * 50, 0, 0, 1)
    draw_cube(0, 0, 0, 0.08, 0.25, 0.08, body_color)
    glPopMatrix()

    # Right Arm
    glPushMatrix()
    glTranslatef(0.25, 0.4, 0)
    glRotatef(-arm_angle * 50, 0, 0, 1)
    draw_cube(0, 0, 0, 0.08, 0.25, 0.08, body_color)
    glPopMatrix()

    glPopMatrix()


# ---------------------------------------------------------
# VICTORY CELEBRATION ENGINE
# ---------------------------------------------------------


def init_victory_celebration(winner_color):
    """Gathers winning pieces and choreographs a march-then-dance celebration."""
    winning_is_white = (winner_color == 'HUMANS (WHITE)')

    dancers = []
    for r in range(8):
        for c in range(8):
            p = board_state[r][c]
            if p != '.' and p.isupper() == winning_is_white:
                dancers.append({
                    'type': p,
                    'start_r': r,
                    'start_c': c,
                    'c': float(c),
                    'r': float(r),
                })

    if not dancers:
        return None

    center_x, center_z = 3.5, 3.5
    count = len(dancers)
    for i, dancer in enumerate(dancers):
        angle = (2.0 * math.pi * i / count) - math.pi / 2.0
        radius = min(2.4, 1.2 + count * 0.12)
        dancer['target_c'] = center_x + math.cos(angle) * radius
        dancer['target_r'] = center_z + math.sin(angle) * radius

    return {
        'winner_is_white': winning_is_white,
        'dancers': dancers,
        'phase': 'march',
        'march_progress': 0.0,
        'dance_time': 0.0,
    }


def update_victory_celebration(scene, dt):
    """Marches winners to center, then loops a silly dance."""
    if not scene:
        return

    if scene['phase'] == 'march':
        scene['march_progress'] = min(1.0, scene['march_progress'] + dt * 0.55)
        t = scene['march_progress']
        eased = t * t * (3.0 - 2.0 * t)
        for dancer in scene['dancers']:
            dancer['c'] = dancer['start_c'] + (dancer['target_c'] - dancer['start_c']) * eased
            dancer['r'] = dancer['start_r'] + (dancer['target_r'] - dancer['start_r']) * eased
        if scene['march_progress'] >= 1.0:
            scene['phase'] = 'dance'
    else:
        scene['dance_time'] += dt


def render_victory_celebration(scene):
    """Renders the winning army celebrating on the board."""
    if not scene:
        return

    is_white = scene['winner_is_white']
    dance_time = scene['dance_time'] if scene['phase'] == 'dance' else 0.0

    for i, dancer in enumerate(scene['dancers']):
        if scene['phase'] == 'dance':
            draw_silly_dancer(dancer['c'], 0.0, dancer['r'], dance_time + i * 0.35, is_white)
        else:
            bounce = abs(math.sin(scene['march_progress'] * math.pi * 4.0 + i)) * 0.15
            draw_faction_piece(dancer['c'], bounce, dancer['r'], dancer['type'])


# ---------------------------------------------------------
# HUD OVERLAY & AVATARS
# ---------------------------------------------------------


def draw_avatar_portrait(role):
    surf = pygame.Surface((80, 80), pygame.SRCALPHA)
    if role == 'W':
        pygame.draw.rect(surf, (40, 50, 70), (0, 0, 80, 80), border_radius=10)
        pygame.draw.rect(surf, (180, 190, 210), (0, 0, 80, 80), 3, border_radius=10)
        pygame.draw.circle(surf, (160, 170, 180), (40, 35), 22)
        pygame.draw.rect(surf, (200, 210, 220), (22, 35, 36, 30), border_radius=4)
        pygame.draw.rect(surf, (20, 20, 30), (28, 38, 24, 6))
        pygame.draw.polygon(surf, (200, 40, 40), [(40, 5), (32, 20), (48, 20)])
    else:
        pygame.draw.rect(surf, (60, 20, 20), (0, 0, 80, 80), border_radius=10)
        pygame.draw.rect(surf, (220, 80, 40), (0, 0, 80, 80), 3, border_radius=10)
        pygame.draw.polygon(surf, (180, 40, 30), [(40, 15), (15, 60), (65, 60)])
        pygame.draw.polygon(surf, (240, 200, 80), [(22, 25), (10, 5), (30, 20)])
        pygame.draw.polygon(surf, (240, 200, 80), [(58, 25), (70, 5), (50, 20)])
        pygame.draw.circle(surf, (255, 220, 0), (30, 42), 4)
        pygame.draw.circle(surf, (255, 220, 0), (50, 42), 4)

    return surf


def draw_hud(surface, font_title, font_sub, font_taunt, font_cm, display_size, avatar_surf):
    surface.fill((0, 0, 0, 0))

    if not my_role:
        txt = font_title.render('CONNECTING TO SERVER...', True, (255, 255, 0))
        surface.blit(txt, (20, 20))
        return

    # User hub panel — always drawn with a solid backing so it stays readable over 3D
    hub_width = min(display_size[0] - 20, 560)
    pygame.draw.rect(surface, (10, 10, 20, 215), (10, 10, hub_width, 95), border_radius=10)
    border_color = (120, 140, 200) if my_role == 'W' else (200, 100, 60)
    pygame.draw.rect(surface, border_color, (10, 10, hub_width, 95), 2, border_radius=10)

    surface.blit(avatar_surf, (20, 15))

    faction_name = 'HUMANS (WHITE)' if my_role == 'W' else 'REPTILES & DRAGONS (BLACK)'
    faction_color = (220, 220, 255) if my_role == 'W' else (255, 150, 100)

    is_my_turn = my_role == turn
    in_check = is_king_in_check(board_state, my_role == 'W')

    if game_over:
        status_text = 'GAME OVER - PRESS [R] TO RESTART'
        status_color = (255, 50, 50)
    elif in_check:
        status_text = 'WARNING: YOUR KING IS UNDER ATTACK!'
        status_color = (255, 50, 50)
    else:
        status_text = (
            'YOUR TURN - COMMAND YOUR UNITS'
            if is_my_turn
            else "OPPONENT'S TURN - AWAITING MOVE..."
        )
        status_color = (100, 255, 100) if is_my_turn else (200, 200, 200)

    txt_faction = font_title.render(f'FACTION: {faction_name}', True, faction_color)
    txt_status = font_sub.render(status_text, True, status_color)

    speaker = 'REPTILE COMMANDER:' if my_role == 'W' else 'HUMAN COMMANDER:'
    taunt_color = (255, 100, 100) if my_role == 'W' else (100, 200, 255)
    txt_taunt = font_taunt.render(f'{speaker} "{current_taunt}"', True, taunt_color)

    surface.blit(txt_faction, (115, 15))
    surface.blit(txt_status, (115, 42))
    surface.blit(txt_taunt, (115, 68))

    # --- COMPACT BOTTOM CHECKMATE BANNER ---
    if game_over:
        overlay_height = 100
        overlay_y = display_size[1] - overlay_height
        pygame.draw.rect(surface, (10, 10, 15, 235), (0, overlay_y, display_size[0], overlay_height))
        pygame.draw.rect(surface, (255, 40, 40), (0, overlay_y, display_size[0], 4))

        banner_title = 'CHECKMATE' if victory_type == 'CHECKMATE' else 'STALEMATE'
        txt_cm = font_title.render(banner_title, True, (255, 30, 30))
        rect_cm = txt_cm.get_rect(center=(display_size[0] // 2, overlay_y + 25))
        surface.blit(txt_cm, rect_cm)

        txt_vic = font_title.render(f'VICTORY FOR {winner}!', True, (255, 215, 0))
        rect_vic = txt_vic.get_rect(center=(display_size[0] // 2, overlay_y + 50))
        surface.blit(txt_vic, rect_vic)

        txt_rst = font_sub.render('PRESS [ R ] TO RESTART GAME', True, (200, 200, 200))
        rect_rst = txt_rst.get_rect(center=(display_size[0] // 2, overlay_y + 75))
        surface.blit(txt_rst, rect_rst)


def render_hud_overlay(hud_surface, display_size):
    """Blit the 2D HUD as an OpenGL texture so it always sits above the 3D scene."""
    width, height = display_size
    tex_data = pygame.image.tostring(hud_surface, 'RGBA', True)

    glDisable(GL_DEPTH_TEST)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glEnable(GL_TEXTURE_2D)

    tex_id = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, tex_id)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, width, height, 0, GL_RGBA, GL_UNSIGNED_BYTE, tex_data)

    glMatrixMode(GL_PROJECTION)
    glPushMatrix()
    glLoadIdentity()
    glOrtho(0, width, height, 0, -1, 1)
    glMatrixMode(GL_MODELVIEW)
    glPushMatrix()
    glLoadIdentity()

    glColor4f(1.0, 1.0, 1.0, 1.0)
    glBegin(GL_QUADS)
    glTexCoord2f(0.0, 0.0)
    glVertex2i(0, 0)
    glTexCoord2f(1.0, 0.0)
    glVertex2i(width, 0)
    glTexCoord2f(1.0, 1.0)
    glVertex2i(width, height)
    glTexCoord2f(0.0, 1.0)
    glVertex2i(0, height)
    glEnd()

    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)

    glDisable(GL_TEXTURE_2D)
    glEnable(GL_DEPTH_TEST)
    glDeleteTextures([tex_id])


# ---------------------------------------------------------
# NETWORK & GAME LOGIC
# ---------------------------------------------------------


def receive_network_data(s):
    global my_role
    try:
        role_data = s.recv(1024).decode('utf-8').strip()
        if role_data in ['W', 'B']:
            my_role = role_data

        while True:
            data = s.recv(1024)
            if not data:
                break
            payload = data.decode('utf-8').strip()
            network_queue.put(payload)
    except Exception as e:
        print(f'[CLIENT] Network error: {e}')


def connect_to_server():
    global sock
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((SERVER_HOST, SERVER_PORT))
        t = threading.Thread(target=receive_network_data, args=(sock,), daemon=True)
        t.start()
        return True
    except Exception as e:
        print(f'[CLIENT] Connection failed: {e}')
        return False


def encode_move(from_sq, to_sq):
    return f'{from_sq[0]}{from_sq[1]}{to_sq[0]}{to_sq[1]}'


def decode_move(payload):
    r1, c1, r2, c2 = map(int, payload)
    return (r1, c1), (r2, c2)


def trigger_taunt(is_capture):
    global current_taunt
    if turn == 'W':
        pool = REPTILE_TAUNTS_CAPTURE if is_capture else REPTILE_TAUNTS_NORMAL
        current_taunt = random.choice(pool)
    else:
        pool = HUMAN_TAUNTS_CAPTURE if is_capture else HUMAN_TAUNTS_NORMAL
        current_taunt = random.choice(pool)


def check_endgame_condition(next_turn_color):
    """Evaluates checkmate/stalemate immediately following a move."""
    global game_over, winner, victory_type, victory_scene
    next_is_white = (next_turn_color == 'W')
    if not has_any_legal_moves(next_is_white):
        game_over = True
        if is_king_in_check(board_state, next_is_white):
            victory_type = 'CHECKMATE'
            winner = 'HUMANS (WHITE)' if not next_is_white else 'REPTILES (BLACK)'
            victory_scene = init_victory_celebration(winner)
        else:
            victory_type = 'STALEMATE'
            winner = 'STALEMATE (DRAW)'


def reset_game():
    global board_state, turn, selected_sq, valid_moves, flying_objects, animating_piece, game_over, winner, victory_type, victory_scene, current_taunt
    board_state = [row[:] for row in INITIAL_BOARD]
    turn = 'W'
    selected_sq = None
    valid_moves = []
    flying_objects = []
    animating_piece = None
    game_over = False
    winner = None
    victory_type = None
    victory_scene = None
    current_taunt = 'Game restarted. Prepare for battle!'


def apply_move(from_sq, to_sq):
    global turn, animating_piece
    sr, sc = from_sq
    r, c = to_sq

    moving_piece = board_state[sr][sc]
    target_piece = board_state[r][c]
    is_capture = target_piece != '.'

    if is_capture:
        trigger_knockout_physics(target_piece, r, c, sr, sc)
        if sound_capture:
            sound_capture.play()
    else:
        if sound_move:
            sound_move.play()

    board_state[r][c] = moving_piece
    board_state[sr][sc] = '.'

    animating_piece = {
        'p': moving_piece,
        'start_x': float(sc),
        'start_z': float(sr),
        'target_x': float(c),
        'target_z': float(r),
        'target_sq': (r, c),
        'progress': 0.0,
        'speed': 3.0,
    }

    trigger_taunt(is_capture)

    turn = 'B' if turn == 'W' else 'W'
    check_endgame_condition(turn)


def get_clicked_square(mouse_x, mouse_y, display_size):
    viewport = glGetIntegerv(GL_VIEWPORT)
    modelview = glGetDoublev(GL_MODELVIEW_MATRIX)
    projection = glGetDoublev(GL_PROJECTION_MATRIX)

    win_y = viewport[3] - mouse_y
    near = gluUnProject(mouse_x, win_y, 0.0, modelview, projection, viewport)
    far = gluUnProject(mouse_x, win_y, 1.0, modelview, projection, viewport)

    ray_dir = (far[0] - near[0], far[1] - near[1], far[2] - near[2])
    if abs(ray_dir[1]) < 1e-6:
        return None

    t = -near[1] / ray_dir[1]
    hit_x = near[0] + t * ray_dir[0]
    hit_z = near[2] + t * ray_dir[2]

    col = int(round(hit_x))
    row = int(round(hit_z))

    if 0 <= col < 8 and 0 <= row < 8:
        return (row, col)
    return None


def trigger_knockout_physics(p_code, r, c, attacker_r, attacker_c):
    dx = c - attacker_c
    dz = r - attacker_r
    length = max((dx**2 + dz**2) ** 0.5, 0.1)

    is_kick = random.choice([True, False])
    speed = 6.0 if is_kick else 8.0
    vy = 10.0 if is_kick else 5.0

    flying_objects.append({
        'p': p_code,
        'x': float(c),
        'y': 0.0,
        'z': float(r),
        'vx': (dx / length) * speed,
        'vy': vy,
        'vz': (dz / length) * speed,
        'rot_x': 0.0,
        'rot_y': 0.0,
        'spin_x': random.uniform(300, 600),
        'spin_y': random.uniform(300, 600),
    })


def handle_click(clicked_sq):
    global selected_sq, valid_moves
    if game_over or not clicked_sq or animating_piece:
        return

    if my_role and my_role != turn:
        return

    r, c = clicked_sq
    piece_at_target = board_state[r][c]

    if selected_sq:
        sr, sc = selected_sq

        if (r, c) in valid_moves:
            move_payload = encode_move((sr, sc), (r, c))
            apply_move((sr, sc), (r, c))

            if sock:
                try:
                    sock.sendall(move_payload.encode('utf-8'))
                except Exception as e:
                    print(f'[CLIENT] Failed to send move: {e}')

            selected_sq = None
            valid_moves = []
        elif piece_at_target != '.' and (
                (turn == 'W' and piece_at_target.isupper())
                or (turn == 'B' and piece_at_target.islower())
        ):
            selected_sq = (r, c)
            valid_moves = get_legal_moves(r, c)
        else:
            selected_sq = None
            valid_moves = []
    else:
        if piece_at_target != '.' and (
                (turn == 'W' and piece_at_target.isupper())
                or (turn == 'B' and piece_at_target.islower())
        ):
            selected_sq = (r, c)
            valid_moves = get_legal_moves(r, c)


def main():
    global camera_rot_y, camera_pitch, animating_piece, sound_move, sound_capture

    pygame.init()
    pygame.font.init()

    sound_move, sound_capture = init_audio_effects()

    if not connect_to_server():
        print('[CLIENT] Offline mode enabled.')

    display = (1024, 768)
    screen = pygame.display.set_mode(display, DOUBLEBUF | OPENGL)
    pygame.display.set_caption('3D Chess: Humans vs Reptiles')

    font_title = pygame.font.SysFont('Consolas', 20, bold=True)
    font_sub = pygame.font.SysFont('Consolas', 16, bold=True)
    font_taunt = pygame.font.SysFont('Consolas', 15, italic=True)
    font_cm = pygame.font.SysFont('Impact', 72, bold=True)

    glEnable(GL_DEPTH_TEST)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    clock = pygame.time.Clock()

    camera_configured = False
    avatar_surf = None
    time_accum = 0.0
    hud_surface = pygame.Surface(display, pygame.SRCALPHA)

    running = True
    while running:
        dt = clock.tick(60) / 1000.0
        time_accum += dt

        if not camera_configured and my_role:
            if my_role == 'W':
                camera_rot_y = 0.0
            elif my_role == 'B':
                camera_rot_y = 180.0
            avatar_surf = draw_avatar_portrait(my_role)
            camera_configured = True

        while not network_queue.empty():
            remote_payload = network_queue.get()
            from_sq, to_sq = decode_move(remote_payload)
            apply_move(from_sq, to_sq)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == MOUSEBUTTONDOWN and event.button == 1:
                mx, my = pygame.mouse.get_pos()
                clicked_sq = get_clicked_square(mx, my, display)
                handle_click(clicked_sq)
            elif event.type == KEYDOWN:
                if event.key == K_r:
                    reset_game()

        keys = pygame.key.get_pressed()
        if keys[K_LEFT]:
            camera_rot_y -= 1.5
        if keys[K_RIGHT]:
            camera_rot_y += 1.5

        if animating_piece:
            animating_piece['progress'] += dt * animating_piece['speed']
            if animating_piece['progress'] >= 1.0:
                animating_piece = None

        if game_over and victory_scene:
            update_victory_celebration(victory_scene, dt)

        for obj in flying_objects[:]:
            obj['x'] += obj['vx'] * dt
            obj['y'] += obj['vy'] * dt
            obj['z'] += obj['vz'] * dt
            obj['vy'] -= 25.0 * dt
            obj['rot_x'] += obj['spin_x'] * dt
            obj['rot_y'] += obj['spin_y'] * dt
            if obj['y'] < -2.0:
                flying_objects.remove(obj)

        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glLoadIdentity()
        gluPerspective(45, (display[0] / display[1]), 0.1, 50.0)

        # Pull camera further back (-13.0) and lift slightly (-1.0) so full board is visible
        glTranslatef(0.0, -1.0, -13.0)
        glRotatef(camera_pitch, 1, 0, 0)
        glRotatef(camera_rot_y, 0, 1, 0)

        # Center the board's (3.5, 3.5) midpoint directly on the pivot point
        glTranslatef(-3.5, 0.0, -3.5)

        # Draw the Board
        for r in range(8):
            for c in range(8):
                is_light = (r + c) % 2 == 0
                color = (0.7, 0.7, 0.7) if is_light else (0.3, 0.3, 0.3)

                if selected_sq == (r, c):
                    color = (0.3, 0.8, 0.3)
                elif (r, c) in valid_moves:
                    color = (0.8, 0.8, 0.3)

                draw_cube(c, -0.1, r, 0.48, 0.1, 0.48, color)

        # Draw Static Pieces
        for r in range(8):
            for c in range(8):
                p = board_state[r][c]
                if p != '.':
                    is_celebrating = False
                    if game_over and victory_scene:
                        for dancer in victory_scene['dancers']:
                            if (r, c) == (dancer['start_r'], dancer['start_c']):
                                is_celebrating = True
                                break

                    is_animating = (
                            animating_piece and animating_piece['target_sq'] == (r, c)
                    )

                    if not is_celebrating and not is_animating:
                        draw_faction_piece(float(c), 0.0, float(r), p)

        # Draw Animating Moves
        if animating_piece:
            prog = animating_piece['progress']
            cur_x = animating_piece['start_x'] + (
                    animating_piece['target_x'] - animating_piece['start_x']
            ) * prog
            cur_z = animating_piece['start_z'] + (
                    animating_piece['target_z'] - animating_piece['start_z']
            ) * prog
            cur_y = abs(math.sin(prog * math.pi)) * 1.5

            draw_faction_piece(cur_x, cur_y, cur_z, animating_piece['p'])

        # Draw Victory Celebration
        if game_over and victory_scene:
            render_victory_celebration(victory_scene)

        # Draw Captured Flying Objects
        for obj in flying_objects:
            glPushMatrix()
            glTranslatef(obj['x'], obj['y'], obj['z'])
            glRotatef(obj['rot_x'], 1, 0, 0)
            glRotatef(obj['rot_y'], 0, 1, 0)
            draw_faction_piece(0, 0, 0, obj['p'])
            glPopMatrix()

        draw_hud(
            hud_surface,
            font_title,
            font_sub,
            font_taunt,
            font_cm,
            display,
            avatar_surf,
        )
        render_hud_overlay(hud_surface, display)

        pygame.display.flip()

    pygame.quit()


if __name__ == '__main__':
    main()