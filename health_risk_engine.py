"""
Personalized Health Risk Engine
--------------------------------
Maps a (predicted) AQI value + a user health profile to:
  - a CPCB AQI category
  - a personalized risk level (may be escalated for sensitive groups)
  - a general, non-prescriptive recommendation

Health profile groups (WHO/CPCB aligned): healthy_adult, elderly, children, asthma
"""

import pandas as pd

# ---- CPCB official AQI category breakpoints ----
CPCB_CATEGORIES = [
    (0, 50, 'Good'),
    (51, 100, 'Satisfactory'),
    (101, 200, 'Moderate'),
    (201, 300, 'Poor'),
    (301, 400, 'Very Poor'),
    (401, 10000, 'Severe'),
]

CATEGORY_ORDER = ['Good', 'Satisfactory', 'Moderate', 'Poor', 'Very Poor', 'Severe']

# CPCB's own published health-impact descriptions per category (general population)
CPCB_HEALTH_IMPACT = {
    'Good': 'Minimal impact.',
    'Satisfactory': 'Minor breathing discomfort to sensitive people.',
    'Moderate': 'Breathing discomfort to people with lung disease, children and older adults.',
    'Poor': 'Breathing discomfort on prolonged exposure to most people.',
    'Very Poor': 'Respiratory illness on prolonged exposure.',
    'Severe': 'Affects healthy people and seriously impacts those with existing diseases.',
}

# Sensitive profiles are flagged by CPCB starting from 'Satisfactory' onward.
SENSITIVE_PROFILES = {'elderly', 'children', 'asthma'}

# How many category-levels to escalate perceived risk for sensitive profiles,
# once AQI is in a category where CPCB explicitly calls out sensitive-group impact.
ESCALATION_START_INDEX = CATEGORY_ORDER.index('Satisfactory')

GENERAL_RECOMMENDATIONS = {
    'Good':          "Air quality is good — no precautions needed for outdoor activity.",
    'Satisfactory':  "Air quality is acceptable. Unusually sensitive individuals may notice minor effects.",
    'Moderate':      "Consider reducing prolonged/heavy outdoor exertion, especially if you notice symptoms.",
    'Poor':          "Reduce prolonged outdoor exertion. Consider limiting outdoor activity during peak hours.",
    'Very Poor':     "Avoid outdoor exertion. Stay indoors as much as possible, especially at peak pollution hours.",
    'Severe':        "Avoid all outdoor physical activity. Remain indoors and follow guidance from a healthcare provider if you experience symptoms.",
}

PROFILE_SPECIFIC_NOTE = {
    'healthy_adult': {},
    'elderly': {
        'Moderate': "As an older adult, consider limiting prolonged outdoor exertion today.",
        'Poor': "As an older adult, minimize outdoor activity and monitor for any breathing discomfort.",
        'Very Poor': "As an older adult, stay indoors as much as possible today.",
        'Severe': "As an older adult, remain indoors; seek medical advice if you feel unwell.",
    },
    'children': {
        'Moderate': "Consider limiting children's prolonged outdoor play today.",
        'Poor': "Limit children's outdoor play, especially strenuous activity.",
        'Very Poor': "Keep children indoors as much as possible today.",
        'Severe': "Keep children indoors; avoid outdoor activity entirely today.",
    },
    'asthma': {
        'Moderate': "If you have asthma or a respiratory condition, keep rescue medication accessible and watch for symptoms.",
        'Poor': "If you have asthma or a respiratory condition, consider limiting outdoor exertion and keep medication accessible.",
        'Very Poor': "If you have asthma or a respiratory condition, avoid outdoor activity and follow your action plan.",
        'Severe': "If you have asthma or a respiratory condition, stay indoors and follow your doctor's guidance closely today.",
    },
}


def get_cpcb_category(aqi_value):
    for low, high, label in CPCB_CATEGORIES:
        if low <= aqi_value <= high:
            return label
    return 'Severe'


def get_personalized_risk(aqi_value, profile='healthy_adult'):
    """Returns dict with category, personalized_risk_level, and recommendation text."""
    category = get_cpcb_category(aqi_value)
    cat_idx = CATEGORY_ORDER.index(category)

    personalized_idx = cat_idx
    if profile in SENSITIVE_PROFILES and cat_idx >= ESCALATION_START_INDEX:
        # escalate one level for sensitive groups (capped at 'Severe')
        personalized_idx = min(cat_idx + 1, len(CATEGORY_ORDER) - 1)

    personalized_level = CATEGORY_ORDER[personalized_idx]

    recommendation = GENERAL_RECOMMENDATIONS[personalized_level]
    extra_note = PROFILE_SPECIFIC_NOTE.get(profile, {}).get(category, "")

    return {
        'aqi': aqi_value,
        'official_category': category,
        'profile': profile,
        'personalized_risk_level': personalized_level,
        'recommendation': recommendation,
        'profile_note': extra_note,
    }


if __name__ == '__main__':
    # Demo: run all profiles across a range of example AQI values
    example_aqis = [45, 90, 150, 250, 350, 450]
    profiles = ['healthy_adult', 'elderly', 'children', 'asthma']

    rows = []
    for aqi in example_aqis:
        for profile in profiles:
            rows.append(get_personalized_risk(aqi, profile))

    result_df = pd.DataFrame(rows)
    result_df.to_csv('models/health_risk_engine_demo.csv', index=False)
    print(result_df.to_string(index=False))
