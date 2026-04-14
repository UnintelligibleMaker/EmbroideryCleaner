import os
import logging
from embroidery_lib import EmbroideryPattern

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s'
)
logger = logging.getLogger(__name__)


def setup_directories(examples_dir):
    """Sets up the output directories and returns their paths."""
    output_dir = os.path.join(examples_dir, "outputs")
    pes_output_dir = os.path.join(output_dir, "pes")
    svg_output_dir = os.path.join(output_dir, "svg")
    guide_output_dir = os.path.join(output_dir, "guides")

    os.makedirs(pes_output_dir, exist_ok=True)
    os.makedirs(svg_output_dir, exist_ok=True)
    os.makedirs(guide_output_dir, exist_ok=True)

    return pes_output_dir, svg_output_dir, guide_output_dir


def process_pes_file(pes_file, threshold, pes_output_dir, svg_output_dir, guide_output_dir):
    """Processes a single PES file and saves the results."""
    base_name = os.path.splitext(os.path.basename(pes_file))[0]
    svg_file = os.path.join(svg_output_dir, f"{base_name}_modified.svg")
    new_pes = os.path.join(pes_output_dir, f"{base_name}_modified.pes")
    guide_file = os.path.join(guide_output_dir, f"{base_name}_modified.txt")
    examples_dir = os.path.dirname(pes_file)

    logger.debug("-" * 40)
    logger.info(f"Processing {pes_file}...")

    try:
        emb = EmbroideryPattern(pes_file)
    except Exception as e:
        logger.error(f"Failed to load {pes_file}: {e}")
        return

    original_count = len(emb.get_pattern().stitches)
    logger.debug(f"Original stitches: {original_count}")

    # Verification of original file
    logger.debug(f"Verifying original file (threshold={threshold})...")
    is_clean, issues = emb.verify_cleanliness(threshold=threshold)
    if is_clean:
        logger.info("Original file is CLEAN.")
    else:
        logger.info(f"Original file is DIRTY. Found {len(issues)} issues.")
        logger.debug(f"  First 5 issues: {issues[:5]}")

    # 1. Color corrections from CSV if it exists (BEFORE other modifications)
    csv_file = os.path.join(examples_dir, f"{base_name}.csv")
    colors_corrected = 0
    if os.path.exists(csv_file):
        logger.info(f"Applying color corrections from {csv_file}...")
        colors_corrected = emb.sync_colors_with_csv(csv_file)

    # 2. Applying jump-to-trim modification
    logger.debug("Applying jump-to-trim modification...")
    jump_lengths = emb.remove_jump_stitches(threshold=threshold)

    # 3. Fixing stop-trim pairs
    logger.debug("Fixing stop-trim pairs...")
    pairs_fixed = emb.fix_stop_trim_pairs()

    # 4. Removing lone stitches
    logger.debug("Removing lone stitches...")
    lone_removed = emb.remove_lone_stitches()

    # 5. Final fix for stop-trim pairs (after other modifications might have changed CC/STOP)
    logger.debug("Final stop-trim pair check...")
    emb.fix_stop_trim_pairs()

    modified_count = len(emb.get_pattern().stitches)
    total_threads = len(emb.get_pattern().threadlist)
    logger.debug(f"Stop-trim pairs fixed/added: {pairs_fixed}")
    logger.debug(f"Lone stitches removed: {lone_removed}")
    logger.debug(f"Colors corrected from CSV: {colors_corrected}")
    logger.debug(f"Final thread count: {total_threads}")

    # Summary of jump stitches
    if jump_lengths:
        min_len = min(jump_lengths)
        max_len = max(jump_lengths)
        logger.info(f"Jump stitches handled: {len(jump_lengths)} (Min: {min_len:.2f}, Max: {max_len:.2f})")

        logger.debug("Individual jump lengths:")
        for i, length in enumerate(jump_lengths, 1):
            logger.debug(f"Jump {i}: {length:.2f}")

    logger.info(f"New machine commands added: {modified_count - original_count} ({original_count} -> {modified_count})")
    logger.info(f"Colors corrected: {colors_corrected} ({total_threads} total colors)")

    # Verification of modified file
    logger.debug("Verifying modified pattern...")
    is_clean, issues = emb.verify_cleanliness(threshold=threshold)
    if is_clean:
        logger.info("Modified pattern is CLEAN.")
    else:
        logger.info(f"Modified pattern is DIRTY. Found {len(issues)} issues.")
        for issue in issues:
            logger.debug(f"  - {issue}")

    # Save results
    logger.debug(f"Saving modified SVG to {svg_file}...")
    emb.save_as_svg(svg_file)

    logger.debug(f"Saving modified PES to {new_pes}...")
    emb.save_as_pes(new_pes)

    logger.debug(f"Generating guide to {guide_file}...")
    emb.generate_guide(guide_file)

    # Reload and verify final PES
    logger.debug(f"Reloading {new_pes} for final verification...")
    try:
        final_emb = EmbroideryPattern(new_pes)
        is_clean, issues = final_emb.verify_cleanliness(threshold=threshold)
        if is_clean:
            logger.info(f"FINAL verification: {new_pes} is CLEAN.")
        else:
            logger.info(f"FINAL verification: {new_pes} is DIRTY. Found {len(issues)} issues.")
            for issue in issues:
                logger.debug(f"  - {issue}")
    except Exception as e:
        logger.error(f"Failed to reload and verify {new_pes}: {e}")


def main():
    examples_dir = "Examples"
    threshold = 40

    pes_output_dir, svg_output_dir, guide_output_dir = setup_directories(examples_dir)

    # Get all .pes files in the Examples directory
    pes_files = [f for f in os.listdir(examples_dir) if f.lower().endswith(".pes") and "_modified" not in f]

    for filename in pes_files:
        pes_path = os.path.join(examples_dir, filename)
        process_pes_file(pes_path, threshold, pes_output_dir, svg_output_dir, guide_output_dir)

    logger.debug("-" * 40)
    logger.info("All files processed!")


if __name__ == "__main__":
    main()
