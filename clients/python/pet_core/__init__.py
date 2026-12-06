"""pet-core: shared pet behaviour (Python client). See SPEC.md at the repository root."""

from .model import (CURRENT_VERSION, DEFAULT_MOOD, DEFAULT_NAMES, MAX_TREATS, UNLIMITED_TREATS, ZERO,
                    MoodRules, NameRules, PetMode, PetRandom, PetRecord, PetState, Vec3, clean_name,
                    default_name, distance, effective_mode, field_text, flat_distance, mode_char, new_id,
                    next_hold_mode, parse_mode, safe_id, sanitize_name, suggest_names, validate_name)
from .rules import (Bond, BondRules, advance_to, authorize, can_interact, clamp_mood, command_group, feed,
                    grant, hungry, odds_succeeds, owned_by, pat, revoke, sad, send_to, set_mode, tame_attempt,
                    tame_check, tame_ends_session, transfer, wants_treat)
from .follow import FollowController, FollowDecision, FollowInput, FollowRules, behind_of
from .commands import HoldPress, PressRules, SendRules, looked_at, pick_send, spread, validate_send
from .wire import (DEFAULT_HEADER, LoadOptions, SaveFormatError, decode_roster, encode_roster, f1, read_save,
                   round_half_even, write_save)

__version__ = "0.2.0"
