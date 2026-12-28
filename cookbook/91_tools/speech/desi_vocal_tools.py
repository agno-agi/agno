"""Compare the default and fixed-voice DesiVocal tool lists without an API call."""

from agno.tools.desi_vocal import DesiVocalTools

if __name__ == "__main__":
    # Use a placeholder key and leave the retired public service untouched.
    original = DesiVocalTools(api_key="offline")
    fixed_voice = DesiVocalTools(api_key="offline", enable_get_voices=False)

    print("Default tools:", ", ".join(original.get_functions()))
    print("Fixed voice tools:", ", ".join(fixed_voice.get_functions()))
    print("Configured voice ID:", fixed_voice.voice_id)
    print("No speech request was sent.")
