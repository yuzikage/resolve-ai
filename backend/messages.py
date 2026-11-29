from . import config
from .policy import tat_days

EXACT_TEMPLATES = {
    "CREDITED", "OVER_LIMIT_PENDING", "OVER_LIMIT_CONFIRMED", "RATE_LIMIT",
    "BANK_SUCCESS_SHOP_FAILED", "SIGNALS_DISAGREE", "BANK_UNAVAILABLE",
}

TEMPLATES = {
    "en": {
        "INFORM": "Your payment of Rs {amount} to {merchant} is being checked. Under RBI rules a failed payment should be reversed within {tat_days} day(s). We will keep you updated.",
        "CREDITED": "The bank confirmed the debit and the shop confirmed it was unpaid. We added a temporary credit of Rs {amount} to your wallet. It will adjust automatically when the bank reverses the payment.",
        "RECONCILED": "Your bank has reversed Rs {amount}. The temporary credit has been adjusted. You do not need to do anything.",
        "CASE": "Your case needs a closer look. A specialist has the full details and will contact you. Reference: {case_id}.",
        "CHECKING": "Your bank is not responding right now. We are checking and will update you.",
        "OVER_LIMIT_PENDING": "We're checking your Rs {amount} payment and waiting for the bank's result. We've opened case #{case_id} and will update you when the bank responds.",
        "OVER_LIMIT_CONFIRMED": "The bank confirmed that your Rs {amount} payment failed. That amount exceeds the Rs {credit_cap} wallet credit limit, so we couldn't add a temporary credit. Case #{case_id} is with our team for review, and we'll keep you updated.",
        "RATE_LIMIT": "You've already received the daily limit of {daily_limit} temporary wallet credits, so we couldn't add one for this payment. We'll still check your failed payments. Our team will keep you updated on case #{case_id}.",
        "BANK_SUCCESS_SHOP_FAILED": "The bank says your Rs {amount} payment went through, but the shop says it failed. Our team is checking both records in case #{case_id} and will keep you updated.",
        "SIGNALS_DISAGREE": "The bank and shop gave different answers about your Rs {amount} payment. Our team is checking both records in case #{case_id} and will keep you updated.",
        "BANK_UNAVAILABLE": "Your bank hasn't responded to our checks, so we can't confirm what happened to your Rs {amount} payment yet. Our team is reviewing case #{case_id} and will keep you updated.",
    },
    "hi": {
        "INFORM": "{merchant} को आपका ₹{amount} का भुगतान जाँचा जा रहा है। RBI के नियमों के अनुसार असफल भुगतान {tat_days} दिन के भीतर वापस होना चाहिए। हम आपको अपडेट देते रहेंगे।",
        "CREDITED": "बैंक ने खाते से राशि कटने की पुष्टि की और दुकान ने बताया कि उसे भुगतान नहीं मिला। हमने आपके वॉलेट में ₹{amount} की अस्थायी राशि जमा की है। बैंक से राशि वापस आने पर यह अपने आप समायोजित हो जाएगी।",
        "RECONCILED": "आपके बैंक ने ₹{amount} वापस कर दिए हैं। अस्थायी राशि समायोजित हो गई है। आपको कुछ करने की ज़रूरत नहीं है।",
        "CASE": "आपके मामले को विशेषज्ञ देखेंगे। पूरी जानकारी उनके पास है और वे आपसे संपर्क करेंगे। संदर्भ: {case_id}।",
        "CHECKING": "आपका बैंक अभी जवाब नहीं दे रहा है। हम जाँच कर रहे हैं और आपको अपडेट देंगे।",
        "OVER_LIMIT_PENDING": "हम आपके ₹{amount} के भुगतान की जाँच कर रहे हैं और हमें बैंक के जवाब का इंतज़ार है। हमने मामला #{case_id} दर्ज किया है और बैंक का जवाब आने पर आपको बताएँगे।",
        "OVER_LIMIT_CONFIRMED": "बैंक ने पुष्टि की है कि आपका ₹{amount} का भुगतान असफल रहा। यह राशि वॉलेट में अस्थायी क्रेडिट की ₹{credit_cap} की सीमा से ज़्यादा है, इसलिए हम इसे जमा नहीं कर सके। हमारी टीम मामला #{case_id} देख रही है और आपको अपडेट देगी।",
        "RATE_LIMIT": "आज आपके वॉलेट में {daily_limit} अस्थायी क्रेडिट की सीमा पूरी हो चुकी है, इसलिए इस भुगतान के लिए अस्थायी राशि जमा नहीं हो सकी। हम आपके असफल भुगतानों की जाँच जारी रखेंगे। हमारी टीम मामला #{case_id} पर आपको अपडेट देगी।",
        "BANK_SUCCESS_SHOP_FAILED": "बैंक के अनुसार आपका ₹{amount} का भुगतान हो गया, लेकिन दुकान के अनुसार यह असफल रहा। हमारी टीम मामला #{case_id} में दोनों रिकॉर्ड जाँच रही है और आपको अपडेट देगी।",
        "SIGNALS_DISAGREE": "आपके ₹{amount} के भुगतान पर बैंक और दुकान की जानकारी अलग है। हमारी टीम मामला #{case_id} में दोनों रिकॉर्ड जाँच रही है और आपको अपडेट देगी।",
        "BANK_UNAVAILABLE": "बैंक ने हमारी जाँच का जवाब नहीं दिया, इसलिए आपके ₹{amount} के भुगतान की स्थिति अभी पक्की नहीं है। हमारी टीम मामला #{case_id} देख रही है और आपको अपडेट देगी।",
    },
    "gu": {
        "INFORM": "{merchant} ને તમારી ₹{amount} ની ચુકવણી તપાસાઈ રહી છે. RBI ના નિયમો મુજબ નિષ્ફળ ચુકવણી {tat_days} દિવસમાં પાછી મળવી જોઈએ. અમે તમને અપડેટ આપતા રહીશું.",
        "CREDITED": "બેંકે ખાતામાંથી રકમ કપાઈ હોવાની પુષ્ટિ કરી અને દુકાને જણાવ્યું કે ચુકવણી મળી નથી. અમે તમારા વોલેટમાં ₹{amount} ની અસ્થાયી રકમ જમા કરી છે. બેંક રકમ પરત કરશે ત્યારે આ રકમ આપોઆપ સમાયોજિત થઈ જશે.",
        "RECONCILED": "તમારી બેંકે ₹{amount} પાછા આપ્યા છે. અસ્થાયી રકમ સમાયોજિત થઈ ગઈ છે. તમારે કંઈ કરવાનું નથી.",
        "CASE": "તમારા કેસને નિષ્ણાત જોશે. સંપૂર્ણ વિગતો તેમની પાસે છે અને તેઓ તમારો સંપર્ક કરશે. સંદર્ભ: {case_id}.",
        "CHECKING": "તમારી બેંક હાલ જવાબ આપી રહી નથી. અમે તપાસ કરી રહ્યા છીએ અને તમને અપડેટ આપીશું.",
        "OVER_LIMIT_PENDING": "અમે તમારી ₹{amount} ની ચુકવણી તપાસી રહ્યા છીએ અને બેંકના જવાબની રાહ જોઈ રહ્યા છીએ. અમે કેસ #{case_id} નોંધ્યો છે અને બેંકનો જવાબ મળશે ત્યારે તમને જણાવીશું.",
        "OVER_LIMIT_CONFIRMED": "બેંકે પુષ્ટિ કરી છે કે તમારી ₹{amount} ની ચુકવણી નિષ્ફળ ગઈ છે. આ રકમ વોલેટમાં અસ્થાયી ક્રેડિટની ₹{credit_cap} ની મર્યાદા કરતાં વધુ હોવાથી અમે તે જમા કરી શક્યા નથી. અમારી ટીમ કેસ #{case_id} તપાસી રહી છે અને તમને અપડેટ આપશે.",
        "RATE_LIMIT": "આજે તમારા વોલેટમાં {daily_limit} ક્રેડિટની દૈનિક મર્યાદા પૂરી થઈ ગઈ છે, એટલે આ ચુકવણી માટે અસ્થાયી રકમ જમા થઈ શકી નથી. અમે તમારી નિષ્ફળ ચુકવણીઓ તપાસવાનું ચાલુ રાખીશું. અમારી ટીમ તમને કેસ #{case_id} અંગે અપડેટ આપશે.",
        "BANK_SUCCESS_SHOP_FAILED": "બેંકના જણાવ્યા મુજબ તમારી ₹{amount} ની ચુકવણી થઈ ગઈ છે, પરંતુ દુકાનના જણાવ્યા મુજબ તે નિષ્ફળ ગઈ છે. અમારી ટીમ કેસ #{case_id} માં બંને રેકોર્ડ તપાસી રહી છે અને તમને અપડેટ આપશે.",
        "SIGNALS_DISAGREE": "તમારી ₹{amount} ની ચુકવણી વિશે બેંક અને દુકાનની માહિતી જુદી છે. અમારી ટીમ કેસ #{case_id} માં બંને રેકોર્ડ તપાસી રહી છે અને તમને અપડેટ આપશે.",
        "BANK_UNAVAILABLE": "બેંકે અમારી તપાસનો જવાબ આપ્યો નથી, તેથી તમારી ₹{amount} ની ચુકવણીની સ્થિતિની હજુ પુષ્ટિ થઈ નથી. અમારી ટીમ કેસ #{case_id} તપાસી રહી છે અને તમને અપડેટ આપશે.",
    },
}


def case_template(category, bank_status, merchant):
    if category == "OVER_LIMIT":
        return {"PENDING": "OVER_LIMIT_PENDING", "FAILED": "OVER_LIMIT_CONFIRMED"}.get(bank_status, "CASE")
    if category == "AMBIGUOUS" and merchant.get("mismatch"):
        if bank_status == "SUCCESS" and merchant["status"] == "FAILED":
            return "BANK_SUCCESS_SHOP_FAILED"
        return "SIGNALS_DISAGREE"
    return {"RATE_LIMITED": "RATE_LIMIT", "BANK_UNAVAILABLE": "BANK_UNAVAILABLE"}.get(category, "CASE")


def render(key, txn, language, case_id=None):
    return TEMPLATES[language][key].format(
        amount=f'{txn["amount_inr"]:,}', merchant=txn["merchant_id"],
        tat_days=tat_days(txn), case_id=case_id,
        credit_cap=f"{config.CREDIT_CAP_INR:,}",
        daily_limit=config.MAX_PROVISIONAL_CREDITS_PER_USER_PER_DAY,
    )
