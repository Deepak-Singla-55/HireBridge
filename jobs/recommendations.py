def normalize_skills(value):
    return {skill.strip().lower() for skill in value.replace("\n", ",").split(",") if skill.strip()}


def match_skills(candidate_skills, required_skills):
    # Score the distinct requirements so repeated keywords cannot inflate the result.
    candidate = normalize_skills(candidate_skills)
    required = normalize_skills(required_skills)
    matching = candidate & required
    return {
        "percentage": round(100 * len(matching) / len(required)) if required else 0,
        "matching": sorted(matching),
        "missing": sorted(required - candidate),
    }

