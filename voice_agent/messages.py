"""What the agent says. English and Hindi versions; the customer's language comes from the CRM."""
from __future__ import annotations

from .mock_data import SLOT_LABEL

APPLIANCE_NAME = {"AC": "AC", "refrigerator": "refrigerator", "washing_machine": "washing machine",
                  "microwave": "microwave", "other": "appliance"}

T = {
    "greeting": {
        "en": "Hello {name}, this is HomeFix Appliance Care calling about your {appliance} repair visit tomorrow, {slot}.",
        "hi": "नमस्ते {name} जी, मैं HomeFix Appliance Care से बोल रही हूँ। कल {slot} आपके {appliance} की रिपेयर विज़िट है।",
    },
    "menu": {
        "en": "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
        "hi": "कल की विज़िट कन्फ़र्म करने के लिए 1 दबाएँ, कैंसल करने के लिए 2, और समय बदलने के लिए 3 दबाएँ।",
    },
    "wrong_key": {
        "en": "Sorry, {key} is not a valid option.",
        "hi": "माफ़ कीजिए, {key} सही विकल्प नहीं है।",
    },
    "unclear": {
        "en": "Sorry, I didn't understand that.",
        "hi": "माफ़ कीजिए, मैं समझ नहीं पाई।",
    },
    "confirmed": {
        "en": "Thank you, your visit tomorrow is confirmed. I have three quick questions so the technician comes prepared.",
        "hi": "धन्यवाद, कल की विज़िट कन्फ़र्म है। तीन छोटे सवाल पूछूँगी ताकि टेक्नीशियन तैयारी से आए।",
    },
    "cancelled": {
        "en": "Your visit tomorrow is cancelled. You can book again any time. Thank you.",
        "hi": "कल की विज़िट कैंसल कर दी गई है। आप कभी भी दोबारा बुक कर सकते हैं। धन्यवाद।",
    },
    "reschedule": {
        "en": "Sure, let's find a better time. I have three quick questions.",
        "hi": "ज़रूर, हम नया समय तय करते हैं। तीन छोटे सवाल पूछूँगी।",
    },
    "opt_out": {
        "en": "Understood. We have removed your number from our call list and will not call you again. Goodbye.",
        "hi": "ठीक है। आपका नंबर कॉल लिस्ट से हटा दिया गया है, हम दोबारा कॉल नहीं करेंगे। धन्यवाद।",
    },
    "give_up_keys": {
        "en": "I'm sorry we couldn't complete this. A member of our team will contact you today.",
        "hi": "माफ़ कीजिए, यह पूरा नहीं हो पाया। हमारी टीम आज आपसे संपर्क करेगी।",
    },
    "q_problem": {
        "en": "What problem are you facing with the {appliance}?",
        "hi": "{appliance} में क्या दिक्कत आ रही है?",
    },
    "q_landmark": {
        "en": "What is a landmark near your address, so the technician can find you easily?",
        "hi": "आपके पते के पास कोई लैंडमार्क बताइए, ताकि टेक्नीशियन आसानी से पहुँच सके।",
    },
    "q_slot": {
        "en": "Which time suits you tomorrow: 9-11 AM, 11 AM-1 PM, 2-4 PM or 4-6 PM?",
        "hi": "कल कौन सा समय ठीक रहेगा: सुबह 9-11, 11-1, दोपहर 2-4 या शाम 4-6?",
    },
    "q_clarify_afternoon": {
        "en": "Just to be sure: should the technician come at 2-4 PM or 4-6 PM?",
        "hi": "पक्का करने के लिए: टेक्नीशियन 2-4 बजे आए या 4-6 बजे?",
    },
    "q_clarify_morning": {
        "en": "Just to be sure: should the technician come at 9-11 AM or 11 AM-1 PM?",
        "hi": "पक्का करने के लिए: टेक्नीशियन सुबह 9-11 आए या 11-1?",
    },
    "q_clarify_any": {
        "en": "Just to be sure: which of 9-11 AM, 11 AM-1 PM, 2-4 PM or 4-6 PM works best?",
        "hi": "पक्का करने के लिए: 9-11, 11-1, 2-4 या 4-6 में से कौन सा समय ठीक है?",
    },
    "not_home": {
        "en": "No problem. I will release tomorrow's slot so the technician doesn't make a wasted trip. "
              "Our team will message you to pick another day.",
        "hi": "कोई बात नहीं। कल का स्लॉट छोड़ देती हूँ ताकि टेक्नीशियन का चक्कर बेकार न जाए। "
              "हमारी टीम दूसरा दिन तय करने के लिए मैसेज करेगी।",
    },
    "urgent": {
        "en": "That sounds like a safety risk. {advice} I'm connecting this to our team right now so a technician "
              "can be sent on priority.",
        "hi": "यह सुरक्षा का मामला लगता है। {advice} मैं अभी हमारी टीम को बता रही हूँ ताकि टेक्नीशियन जल्दी भेजा जाए।",
    },
    "slot_full": {
        "en": "Sorry, {wanted} tomorrow is fully booked. I've kept your current {current} slot and noted that "
              "you'd prefer {wanted} if it opens up.",
        "hi": "माफ़ कीजिए, कल {wanted} का समय पूरा भर चुका है। आपका {current} वाला स्लॉट रखा है, "
              "और {wanted} खाली होने पर हम बताएँगे।",
    },
    "slot_ok": {
        "en": "{wanted} is available. I've noted it and you will get an SMS confirmation.",
        "hi": "{wanted} उपलब्ध है। नोट कर लिया है, आपको SMS से कन्फ़र्मेशन मिलेगा।",
    },
    "slot_tentative": {
        "en": "I'll pencil you in for {wanted} for now, and our team will call to confirm the exact time.",
        "hi": "अभी के लिए {wanted} रख रही हूँ, सही समय पक्का करने के लिए हमारी टीम कॉल करेगी।",
    },
    "slot_same": {
        "en": "Great, your {current} slot stays as booked.",
        "hi": "ठीक है, आपका {current} वाला स्लॉट वैसे ही रहेगा।",
    },
    "closing": {
        "en": "Thank you, that's all. Have a good day.",
        "hi": "धन्यवाद, बस इतना ही। आपका दिन शुभ हो।",
    },
}


def say(msg_id: str, lang: str, **kw) -> str:
    lang = "hi" if lang == "hi" else "en"
    return T[msg_id][lang].format(**kw)


def slot_label(slot_or_window: str) -> str:
    return SLOT_LABEL.get(slot_or_window, {"morning": "the morning (9 AM-1 PM)", "afternoon": "the afternoon (2-6 PM)",
                                           "evening": "the evening (4-6 PM)", "any": "any time"}.get(slot_or_window, slot_or_window))
