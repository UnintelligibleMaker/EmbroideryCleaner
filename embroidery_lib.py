import pyembroidery
import os
import logging

logger = logging.getLogger(__name__)

class EmbroideryPattern:
    def __init__(self, file_path=None):
        self.pattern = None
        if file_path:
            self.load(file_path)

    def load(self, file_path):
        """Loads a PES or other embroidery format file."""
        self.pattern = pyembroidery.read(file_path)

    def save_as_svg(self, svg_path):
        """Saves the current pattern as an SVG file."""
        if self.pattern:
            pyembroidery.write_svg(self.pattern, svg_path)

    def save_as_pes(self, pes_path):
        """Saves the current pattern as a PES file."""
        if self.pattern:
            # Shift the pattern to the positive quadrant (0,0) to match Brother convention.
            # Brother machines often assume the design starts at (0,0) and use the 
            # PEC header width/height to center it.
            min_x, min_y, max_x, max_y = self.pattern.bounds()
            self.pattern.translate(-min_x, -min_y)
            
            # Use default PES v1.0 for best compatibility with older machines and positive quadrant.
            pyembroidery.write_pes(self.pattern, pes_path)

    def get_pattern(self):
        """Returns the internal pyembroidery pattern object."""
        return self.pattern

    def modify(self, func, **kwargs):
        """Applies a custom modification function to the pattern."""
        if self.pattern:
            return func(self.pattern, **kwargs)
        return None

    def remove_jump_stitches(self, threshold=50):
        """
        Removes long jump stitches by inserting STOP and TRIM commands
        before they occur.
        """
        return self.modify(convert_jumps_to_trim, threshold=threshold)

    def remove_lone_stitches(self):
        """
        Removes lone stitches (STITCH, STOP, TRIM sequence).
        """
        return self.modify(remove_lone_stitches_func)

    def fix_stop_trim_pairs(self):
        """
        Ensures that every STOP is followed by a TRIM, and every TRIM 
        is preceded by a STOP.
        """
        return self.modify(fix_stop_trim_pairs_func)



    def sync_colors_with_csv(self, csv_path):
        """Synchronizes pattern colors with a CSV file."""
        if not self.pattern or not os.path.exists(csv_path):
            return 0
        
        corrections = {}
        try:
            import csv
            with open(csv_path, 'r', encoding='utf-8') as f:
                # Read all lines to handle potential weirdness in header
                lines = f.readlines()
                if not lines:
                    return 0
                
                # Try to parse header
                header = [h.strip() for h in lines[0].split(',')]
                
                # Map column indices
                try:
                    num_idx = header.index('thread number')
                    color_idx = header.index('color')
                    name_idx = header.index('color name')
                except ValueError:
                    # Fallback to simple indices if header names don't match exactly
                    num_idx, color_idx, name_idx = 0, 1, 2

                for line in lines[1:]:
                    parts = [p.strip() for p in line.split(',')]
                    if len(parts) > max(num_idx, color_idx, name_idx):
                        try:
                            t_num = int(parts[num_idx])
                            color_hex = parts[color_idx]
                            name = parts[name_idx]
                            corrections[t_num] = (color_hex, name)
                        except ValueError:
                            continue
        except Exception as e:
            logger.error(f"Error reading CSV {csv_path}: {e}")
            return 0

        if not corrections:
            return 0

        # In order to apply these colors, we need to ensure that every 
        # machine break (STOP or COLOR_CHANGE) corresponds to a new thread entry.
        # We'll convert non-empty segments separated by STOPs to COLOR_CHANGEs
        # and discard redundant markers to ensure 1:1 mapping with CSV.
        new_stitches = []
        stitch_count_in_segment = 0
        for x, y, cmd in self.pattern.stitches:
            if cmd == pyembroidery.STITCH:
                stitch_count_in_segment += 1
                new_stitches.append([x, y, cmd])
            elif cmd in [pyembroidery.STOP, pyembroidery.COLOR_CHANGE]:
                if stitch_count_in_segment > 0:
                    # Real break separating stitches.
                    new_stitches.append([x, y, pyembroidery.COLOR_CHANGE])
                    stitch_count_in_segment = 0
                else:
                    # Skip empty/redundant breaks to stay in sync with segments.
                    pass
            else:
                new_stitches.append([x, y, cmd])
        self.pattern.stitches = new_stitches
        
        # Now sync thread list length with number of COLOR_CHANGE markers
        num_ccs = sum(1 for s in self.pattern.stitches if s[2] == pyembroidery.COLOR_CHANGE)
        
        # If the last segment had stitches, it represents the final thread after the last CC
        # (or the only thread if no CCs). If the design ended exactly on a CC, 
        # that CC already created the last slot.
        num_threads_needed = num_ccs + 1 if stitch_count_in_segment > 0 or not new_stitches else num_ccs
        if num_threads_needed < 1 and self.pattern.stitches:
            num_threads_needed = 1
        
        # Expand or shrink thread list
        while len(self.pattern.threadlist) < num_threads_needed:
            if self.pattern.threadlist:
                last = self.pattern.threadlist[-1]
                new_t = pyembroidery.EmbThread()
                new_t.color = last.color
                new_t.description = last.description
                new_t.brand = getattr(last, 'brand', None)
                new_t.catalog_number = getattr(last, 'catalog_number', None)
                self.pattern.threadlist.append(new_t)
            else:
                self.pattern.threadlist.append(pyembroidery.EmbThread())
        if len(self.pattern.threadlist) > num_threads_needed:
            self.pattern.threadlist = self.pattern.threadlist[:num_threads_needed]
            
        # Ensure all thread objects are unique to avoid shared reference issues
        unique_threads = []
        for t in self.pattern.threadlist:
            new_t = pyembroidery.EmbThread()
            new_t.color = t.color
            new_t.description = t.description
            new_t.brand = getattr(t, 'brand', None)
            new_t.chart = getattr(t, 'chart', None)
            new_t.catalog_number = getattr(t, 'catalog_number', None)
            unique_threads.append(new_t)
        self.pattern.threadlist = unique_threads
        
        # Apply corrections from CSV
        corrected_count = 0
        for t_idx, (color, name) in corrections.items():
            # CSV uses 1-based indexing for "thread number"
            idx = t_idx - 1
            if 0 <= idx < len(self.pattern.threadlist):
                thread = self.pattern.threadlist[idx]
                thread.set_hex_color(color)
                thread.description = name
                corrected_count += 1
        
        # CRITICAL: De-duplicate threads in the list and clear metadata.
        # This ensures that identical color/description pairs are treated as the same
        # unique thread by the PES/PEC writer, avoiding "color sprawl" and 
        # mapping issues where Beige might be pushed to Pink.
        canonical_threads = {} # (color, description) -> EmbThread
        new_threadlist = []
        for thread in self.pattern.threadlist:
            # We use color and description as the identity
            color_val = thread.color & 0xFFFFFF
            desc = thread.description if thread.description else ""
            key = (color_val, desc)
            
            if key in canonical_threads:
                canonical_thread = canonical_threads[key]
            else:
                # Create a fresh thread object with NO extra metadata
                canonical_thread = pyembroidery.EmbThread()
                canonical_thread.color = color_val
                canonical_thread.description = desc
                # Explicitly clear all other fields that affect EmbThread.__eq__
                canonical_thread.brand = None
                canonical_thread.catalog_number = None
                canonical_thread.details = None
                canonical_thread.weight = None
                canonical_thread.chart = None
                canonical_threads[key] = canonical_thread
            
            new_threadlist.append(canonical_thread)
            
        self.pattern.threadlist = new_threadlist
        
        return corrected_count

    def generate_guide(self, guide_path):
        """Generates a text guide listing threads, stitch counts, and colors."""
        if not self.pattern:
            return

        dir_name = os.path.dirname(guide_path)
        if dir_name:
            os.makedirs(dir_name, exist_ok=True)
        
        # Get the modified steps
        modified_steps = self._get_steps_from_pattern(self.pattern)
        
        with open(guide_path, 'w') as f:
            f.write(f"Embroidery Guide for {os.path.basename(guide_path)}\n")
            f.write("-" * 80 + "\n")
            f.write(f"{'Step':<6} {'Thread':<8} {'Stitches':<10} {'Color':<10} {'Description'}\n")
            f.write("-" * 80 + "\n")

            for m_step in modified_steps:
                line = (f"{m_step['step_index']:<6} {m_step['thread_num']:<8} {m_step['stitches']:<10} "
                        f"{m_step['color']:<10} {m_step['desc']}")
                f.write(line + "\n")

    def _get_steps_from_pattern(self, pattern):
        """Internal helper to get steps from any pattern object."""
        steps = []
        if not pattern:
            return steps
            
        current_thread_index = 0
        stitch_count = 0
        step_index = 1
        
        for i, (x, y, cmd) in enumerate(pattern.stitches):
            if cmd == pyembroidery.STITCH:
                stitch_count += 1
            
            # Check for segment breaks
            is_break = False
            if cmd in [pyembroidery.COLOR_CHANGE, pyembroidery.STOP, pyembroidery.TRIM, pyembroidery.END]:
                is_break = True
            
            if is_break and stitch_count > 0:
                if current_thread_index < len(pattern.threadlist):
                    thread = pattern.threadlist[current_thread_index]
                    color_hex = thread.hex_color()
                    desc = thread.description if thread.description else f"Thread {current_thread_index + 1}"
                else:
                    color_hex = "#Unknown"
                    desc = "Unknown Thread"
                
                steps.append({
                    'step_index': step_index,
                    'thread_num': current_thread_index + 1,
                    'stitches': stitch_count,
                    'color': color_hex,
                    'desc': desc
                })
                step_index += 1
                stitch_count = 0
            
            if cmd == pyembroidery.COLOR_CHANGE:
                current_thread_index += 1
        return steps

    def verify_cleanliness(self, threshold=50):
        """
        Verifies that the pattern follows the cleanliness rules:
        - No JUMP command distance > threshold.
        - All long jumps must be preceded by COLOR_CHANGE, TRIM, or STOP.
        - Final command must be END.
        - All coordinates within reasonable bounds.
        - STOP/COLOR_CHANGE and TRIM must be paired.
        - Thread list length must equal the number of COLOR_CHANGE markers + 1.
        Returns (is_clean, issues_list)
        """
        if not self.pattern:
            return False, ["No pattern loaded"]

        issues = []
        
        # Rule: Thread list must match COLOR_CHANGE markers
        color_changes = sum(1 for s in self.pattern.stitches if s[2] == pyembroidery.COLOR_CHANGE)
        expected_threads = color_changes + 1
        actual_threads = len(self.pattern.threadlist)
        if actual_threads != expected_threads:
            issues.append(f"Thread list sync error: Expected {expected_threads} threads (CC+1) but found {actual_threads}")

        last_x, last_y = 0, 0
        
        # Buffer to track preceding commands (up to 10 for robustness)
        commands_buffer = []
        has_stitched = False

        for i, (x, y, cmd) in enumerate(self.pattern.stitches):
            if cmd == pyembroidery.STITCH:
                has_stitched = True
            elif cmd in [pyembroidery.STOP, pyembroidery.COLOR_CHANGE]:
                has_stitched = False

            # Check for STOP/COLOR_CHANGE and TRIM pair rule: must be followed by TRIM
            if cmd in [pyembroidery.STOP, pyembroidery.COLOR_CHANGE]:
                if i + 1 < len(self.pattern.stitches):
                    # Check if any of the next 2 commands is TRIM
                    # This handles consecutive identical markers (like CC, CC, TRIM)
                    has_trim = False
                    for j in range(i + 1, min(i + 3, len(self.pattern.stitches))):
                        if self.pattern.stitches[j][2] == pyembroidery.TRIM:
                            has_trim = True
                            break
                    
                    if not has_trim:
                        # Allow COLOR_CHANGE followed by END without a TRIM
                        next_cmd = self.pattern.stitches[i+1][2]
                        if cmd == pyembroidery.COLOR_CHANGE and next_cmd == pyembroidery.END:
                            pass
                        else:
                            cmd_name = "STOP" if cmd == pyembroidery.STOP else "COLOR_CHANGE"
                            issues.append(f"Stitch {i}: {cmd_name} not followed by TRIM")
                elif cmd != pyembroidery.COLOR_CHANGE: # CC at end is sometimes okay if followed by END
                    issues.append(f"Stitch {i}: STOP at end of design without TRIM")
            
            # Check for STOP/COLOR_CHANGE and TRIM pair rule: TRIM must be preceded by break
            if cmd == pyembroidery.TRIM:
                # Look back up to 2 commands for STOP or COLOR_CHANGE
                has_preceding_break = False
                for j in range(max(0, i-2), i):
                    if self.pattern.stitches[j][2] in [pyembroidery.STOP, pyembroidery.COLOR_CHANGE]:
                        has_preceding_break = True
                        break
                
                # Special Case: Skip warning for TRIM within first 5 stitches
                if not has_preceding_break and i > 5:
                    issues.append(f"Stitch {i}: TRIM not preceded by STOP/COLOR_CHANGE")

            # Check for lone stitch pattern: STITCH, STOP, TRIM (or STITCH, TRIM, STOP)
            # This is an artifact of conversion or our jump logic.
            # We skip flagging this at Stitch 0 if it's followed by our stop/trim break
            # as it's a mandatory artifact for some machines/writers.
            if i < len(self.pattern.stitches) - 2 and i > 0:
                s1 = self.pattern.stitches[i]
                s2 = self.pattern.stitches[i+1]
                s3 = self.pattern.stitches[i+2]
                if s1[2] == pyembroidery.STITCH:
                    if (s2[2] in [pyembroidery.STOP, pyembroidery.COLOR_CHANGE] and s3[2] == pyembroidery.TRIM) or \
                       (s2[2] == pyembroidery.TRIM and s3[2] in [pyembroidery.STOP, pyembroidery.COLOR_CHANGE]):
                        
                        # It's a lone stitch if it was preceded by a JUMP
                        if self.pattern.stitches[i-1][2] == pyembroidery.JUMP:
                            issues.append(f"Stitch {i}: Lone STITCH followed by STOP/TRIM sequence")

            # Check bounds
            if abs(x) > 5000 or abs(y) > 5000:
                issues.append(f"Stitch {i}: Coordinate out of reasonable bounds ({x}, {y})")

            dist = ((x - last_x)**2 + (y - last_y)**2)**0.5

            if cmd == pyembroidery.JUMP:
                if dist > threshold:
                    # Ignore jumps that occur before any stitching (placement jumps)
                    # or jumps that occur immediately after another break,
                    # as these would trigger "lone stitch" re-insertion if trimmed.
                    if i == 0 or not has_stitched:
                        last_x, last_y = x, y
                        commands_buffer.append(cmd)
                        continue

                    # Look back for commands that imply a stop/trim
                    has_stop_or_trim = False
                    # Look back up to 8 commands for COLOR_CHANGE, TRIM, or STOP
                    # This handles cases where pyembroidery adds ties/short jumps.
                    # We want to see at least a TRIM or a COLOR_CHANGE to consider it clean.
                    for prev_cmd in reversed(commands_buffer[-8:]):
                        if prev_cmd in [pyembroidery.TRIM, pyembroidery.COLOR_CHANGE]:
                            has_stop_or_trim = True
                            break

                    if not has_stop_or_trim:
                        issues.append(f"Stitch {i}: Long jump ({dist:.2f}) without preceding STOP/TRIM/COLOR_CHANGE")
            
            elif cmd == pyembroidery.STITCH:
                if dist > threshold:
                    if dist > 121:
                        issues.append(f"Stitch {i}: Exceptionally long STITCH ({dist:.2f})")

            commands_buffer.append(cmd)
            last_x, last_y = x, y

        # Check for END command
        if len(self.pattern.stitches) > 0:
            if self.pattern.stitches[-1][2] != pyembroidery.END:
                issues.append("Final command is not END")

        return (len(issues) == 0), issues

def convert_jumps_to_trim(pattern, threshold=50):
    """
    Looks for jump stitches longer than threshold and replaces them with
    a TRIM command followed by the jump. This is the correct way to
    force an automatic machine to stop and cut the thread without
    changing colors or reaching a color limit.
    """
    # First, ensure the pattern is in the positive quadrant (0,0) top-left
    # This makes the first jump from (0,0) meaningful (hoop center to design)
    min_x, min_y, max_x, max_y = pattern.bounds()
    pattern.translate(-min_x, -min_y)

    new_stitches = []
    last_x, last_y = 0, 0
    jump_lengths = []
    has_stitched_since_break = False
    
    for i, (x, y, cmd) in enumerate(pattern.stitches):
        # Track if we've had any stitches to justify a break
        if cmd == pyembroidery.STITCH:
            has_stitched_since_break = True
        elif cmd in [pyembroidery.STOP, pyembroidery.COLOR_CHANGE]:
            has_stitched_since_break = False

        # Check for long jumps to convert to trim
        if cmd == pyembroidery.JUMP:
            dist = ((x - last_x)**2 + (y - last_y)**2)**0.5
            if dist > threshold:
                # Skip the very first jump (placement move) to avoid alignment issues
                # and because machines usually don't need a trim before the first stitch.
                # Also skip if we haven't stitched anything yet (prevents "lone stitch" re-insertion)
                if i == 0 or not has_stitched_since_break:
                    new_stitches.append([x, y, cmd])
                    last_x, last_y = x, y
                    continue

                jump_lengths.append(dist)
                
                # Insert STOP then TRIM at the last position to trigger automatic cut
                # matching the pattern found in the original magpie.pes file.
                # But only if we're not ALREADY at a trim/stop/color-change.
                # We look back a few commands to handle tie-ins/tie-outs.
                has_break = False
                for prev_cmd_tuple in reversed(new_stitches[-8:]):
                    if prev_cmd_tuple[2] in [pyembroidery.TRIM, pyembroidery.STOP, pyembroidery.COLOR_CHANGE]:
                        has_break = True
                        break
                
                if not has_break:
                    new_stitches.append([last_x, last_y, pyembroidery.STOP])
                    new_stitches.append([last_x, last_y, pyembroidery.TRIM])
                    has_stitched_since_break = False
        
        new_stitches.append([x, y, cmd])
        last_x, last_y = x, y
    
    pattern.stitches = new_stitches
    return jump_lengths

def remove_lone_stitches_func(pattern, **kwargs):
    """
    Looks for the pattern STITCH-STOP-TRIM (or similar) where the STITCH
    is a lone needle penetration, and removes the STITCH.
    """
    new_stitches = []
    i = 0
    n = len(pattern.stitches)
    removed_count = 0
    
    while i < n:
        if i < n - 2:
            s1 = pattern.stitches[i]
            s2 = pattern.stitches[i+1]
            s3 = pattern.stitches[i+2]
            
            # Pattern: STITCH, STOP, TRIM (or STITCH, TRIM, STOP)
            # Or: STOP, TRIM at the very start (not lone stitch, but we might want to prune)
            if s1[2] == pyembroidery.STITCH:
                if (s2[2] == pyembroidery.STOP and s3[2] == pyembroidery.TRIM) or \
                   (s2[2] == pyembroidery.TRIM and s3[2] == pyembroidery.STOP):
                    
                    # It's a lone stitch if it was preceded by a JUMP or is the start of design
                    is_lone = False
                    if i == 0:
                        is_lone = True
                    elif i > 0 and pattern.stitches[i-1][2] == pyembroidery.JUMP:
                        is_lone = True
                    
                    if is_lone:
                        # Skip the STITCH, but keep the STOP and TRIM
                        new_stitches.append(s2)
                        new_stitches.append(s3)
                        i += 3
                        removed_count += 1
                        continue
            
            # Also catch the case where a writer re-inserted a STITCH before a STOP
            # (which we want to remove if it's a lone one)
            elif (s1[2] == pyembroidery.STOP and s2[2] == pyembroidery.TRIM) or \
                 (s1[2] == pyembroidery.TRIM and s2[2] == pyembroidery.STOP):
                 # This is just a break, keep it
                 pass
        
        new_stitches.append(pattern.stitches[i])
        i += 1
        
    pattern.stitches = new_stitches
    return removed_count

def fix_stop_trim_pairs_func(pattern, **kwargs):
    """
    Ensures that every STOP is followed by a TRIM, and every TRIM 
    is preceded by a STOP.
    """
    new_stitches = []
    i = 0
    n = len(pattern.stitches)
    added_count = 0
    
    while i < n:
        x, y, cmd = pattern.stitches[i]
        
        # If it's a COLOR_CHANGE, we don't need a STOP before or after it 
        # at the same coordinate, as it's redundant and can cause desync.
        if cmd == pyembroidery.COLOR_CHANGE:
            # Check if there's a STOP right before it at the same location
            if new_stitches and new_stitches[-1][2] == pyembroidery.STOP and \
               new_stitches[-1][0] == x and new_stitches[-1][1] == y:
                new_stitches.pop()
            
            new_stitches.append([x, y, cmd])
            
            # Check if there's a STOP right after it at the same location
            while i + 1 < n and pattern.stitches[i+1][2] == pyembroidery.STOP and \
                  pattern.stitches[i+1][0] == x and pattern.stitches[i+1][1] == y:
                i += 1 # skip it
            
            # Ensure it's followed by a TRIM unless it's at the end
            if i + 1 < n and pattern.stitches[i+1][2] == pyembroidery.TRIM:
                new_stitches.append(pattern.stitches[i+1])
                i += 2
            else:
                if i + 1 < n and pattern.stitches[i+1][2] != pyembroidery.END:
                    new_stitches.append([x, y, pyembroidery.TRIM])
                    added_count += 1
                i += 1
            continue

        # If it's a STOP, ensure next is TRIM
        if cmd == pyembroidery.STOP:
            if i + 1 < n and pattern.stitches[i+1][2] == pyembroidery.TRIM:
                # Already a pair, keep as is
                new_stitches.append([x, y, cmd])
                new_stitches.append(pattern.stitches[i+1])
                i += 2
                continue
            else:
                # Missing TRIM, add it
                new_stitches.append([x, y, cmd])
                new_stitches.append([x, y, pyembroidery.TRIM])
                added_count += 1
                i += 1
                continue
        
        # If it's a TRIM, and we didn't just handle it in the STOP case
        if cmd == pyembroidery.TRIM:
            # Check if it's already preceded by STOP or COLOR_CHANGE
            # within a small window to handle existing design elements.
            has_preceding_break = False
            for prev_s in reversed(new_stitches[-3:]):
                if prev_s[2] in [pyembroidery.STOP, pyembroidery.COLOR_CHANGE]:
                    has_preceding_break = True
                    break
            
            if not has_preceding_break:
                # Precede with STOP
                new_stitches.append([x, y, pyembroidery.STOP])
                added_count += 1
                
            new_stitches.append([x, y, pyembroidery.TRIM])
            i += 1
            continue
            
        new_stitches.append([x, y, cmd])
        i += 1
        
    pattern.stitches = new_stitches
    return added_count



def pes_to_svg(pes_path, svg_path):
    """Simple one-off function to convert PES to SVG using pyembroidery."""
    pattern = pyembroidery.read_pes(pes_path)
    pyembroidery.write_svg(pattern, svg_path)
