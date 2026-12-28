"""Word packs. Each word carries sample clues, used only by practice bots.

Clues never leave the server except when a bot actually plays one.
"""

PACKS: dict[str, dict[str, list[str]]] = {
    "Meetings": {
        "Stand-up": ["Every morning", "Yesterday, today", "Blockers", "Fifteen minutes", "In a circle", "Keep it short"],
        "All-hands": ["Everyone invited", "Leadership talks", "Big slides", "Q and A", "Company news", "Quarterly"],
        "Performance review": ["Nervous", "Once a year", "Self assessment", "Ratings", "With your manager", "Goals"],
        "Interview": ["Best shirt", "Tell me about yourself", "Resume", "Strangers", "First impressions", "Any questions"],
        "Brainstorm": ["Sticky notes", "No bad ideas", "Whiteboard", "Creative", "Markers", "Wild suggestions"],
        "Client call": ["Be polite", "Screen share", "Mute yourself", "Requirements", "Smile", "They pay us"],
        "Product demo": ["Please work", "Live on screen", "New feature", "Wifi fails", "Rehearsed", "Applause"],
        "Retrospective": ["What went well", "Looking back", "End of sprint", "Honest feedback", "Action items", "Lessons"],
        "Team lunch": ["Food arrives", "Split the bill", "Long table", "Once a month", "No laptops", "Who is paying"],
        "Training session": ["Learning", "Certificate", "Slides again", "Mandatory", "Take notes", "Instructor"],
    },
    "Email and deadlines": {
        "Reply all": ["Big mistake", "Everyone saw it", "Inbox flood", "Wrong button", "Regret", "Please stop"],
        "Out of office": ["On a beach", "Automatic", "Back on Monday", "Contact someone else", "Holiday", "Unavailable"],
        "Invoice": ["Finance team", "Numbers", "Please pay", "Due in thirty days", "Attached PDF", "Total amount"],
        "Reminder": ["Gentle", "Again", "Following up", "Bell icon", "Did you see this", "Just checking"],
        "Extension": ["More time", "Just two days", "Ask nicely", "Running late", "Please", "New date"],
        "Password reset": ["Forgot it", "Click the link", "Locked out", "Special character", "Every ninety days", "Not the same one"],
        "Newsletter": ["Unsubscribe", "Nobody reads it", "Monthly", "Marketing", "Updates", "Straight to trash"],
        "Attachment": ["Forgot to add it", "Paperclip", "Too large", "Final version two", "Download", "See below"],
        "Calendar invite": ["Accept or decline", "Double booked", "Half an hour", "Maybe", "Time slot", "Conflict"],
        "Offer letter": ["Good news", "Sign here", "Salary", "Joining date", "Celebrate", "New beginning"],
    },
    "Pantry": {
        "Chai": ["Hot", "Four o'clock", "Ginger", "Small cup", "With biscuits", "Gossip time"],
        "Coffee machine": ["Morning queue", "Makes noise", "Beans", "Out of order", "Press a button", "Caffeine"],
        "Samosa": ["Triangle", "Fried", "Green chutney", "Potato", "Evening snack", "Gone in minutes"],
        "Birthday cake": ["Sing first", "Candles", "Everyone gathers", "Chocolate", "Cut it", "Sugar"],
        "Microwave": ["Beep", "Two minutes", "Fish is banned", "Leftovers", "Spinning plate", "Queue at one"],
        "Water cooler": ["Refill", "Gossip spot", "Big bottle", "Stay hydrated", "Bubbles", "Stand and chat"],
        "Instant noodles": ["Two minutes", "Late night", "Boil", "Masala packet", "Slurp", "Student food"],
        "Tiffin box": ["From home", "Steel", "Stacked", "Lunch", "Share with me", "Smells great"],
        "Biscuits": ["Dunk", "Packet", "Crumbs", "Meeting snack", "Crunchy", "Take two"],
        "Fridge": ["Cold", "Label your food", "Mystery smell", "Someone stole mine", "Hums", "Clean on Friday"],
    },
    "At your desk": {
        "Laptop charger": ["Can I borrow yours", "Two percent", "Tangled", "Plug", "Left it at home", "Low battery"],
        "Headphones": ["Do not disturb", "Music", "Noise cancelling", "Over the ears", "Focus mode", "Can't hear you"],
        "Office chair": ["Spins", "Wheels", "Back pain", "Adjust the height", "Race down the hall", "Sit"],
        "Sticky notes": ["Yellow", "On the monitor", "Falls off", "Tiny reminder", "Square", "Peel"],
        "Whiteboard": ["Do not erase", "Markers", "Diagrams", "On the wall", "Dried out pen", "Boxes and arrows"],
        "Printer": ["Paper jam", "Low ink", "Nobody can fix it", "Noisy", "Second floor", "Needs a driver"],
        "ID card": ["Bad photo", "Around the neck", "Tap to enter", "Forgot it at home", "Security guard", "Lanyard"],
        "Desk plant": ["Needs water", "Green", "Almost dead", "Sunlight", "Low maintenance", "Tiny pot"],
        "Second monitor": ["Extend display", "Productivity", "Cable", "Drag it over", "Side by side", "Extra screen"],
        "Keyboard": ["Clicky", "Crumbs inside", "Shortcuts", "Letters", "Loud typing", "Spill danger"],
    },
    "Office people": {
        "Intern": ["New here", "Eager", "Six months", "Learning", "First job", "Lots of questions"],
        "Manager": ["One to one", "Approves leave", "Many meetings", "Got a minute", "Delegates", "Team lead"],
        "HR": ["Policies", "Hiring", "Fun Friday", "Onboarding", "Confidential", "Please fill the form"],
        "IT support": ["Restart it", "Raise a ticket", "Admin access", "Have you tried", "Cables", "Remote login"],
        "Accountant": ["Spreadsheets", "Tax season", "Receipts", "Balance", "Numbers", "Reimbursement"],
        "Designer": ["Pixels", "Make the logo bigger", "Colours", "Fonts", "Portfolio", "Mockups"],
        "Security guard": ["At the gate", "Sign here", "Night shift", "Uniform", "Knows everyone", "Visitor pass"],
        "Founder": ["Vision", "Started it all", "Pitch", "Works weekends", "Investors", "Big dream"],
        "Salesperson": ["Targets", "Always on the phone", "Commission", "Travels a lot", "Closing", "Persuasive"],
        "Consultant": ["Expensive advice", "Slide deck", "Temporary", "Suit", "Frameworks", "It depends"],
    },
    "Commute and leave": {
        "Traffic jam": ["Late again", "Honking", "Red lights", "Stuck", "Rain makes it worse", "Podcast time"],
        "Metro": ["Mind the gap", "Crowded", "Smart card", "Underground", "No seat", "Next station"],
        "Sick leave": ["Fever", "Cough on the phone", "Doctor's note", "Stay in bed", "Monday morning", "Get well"],
        "Long weekend": ["Plan early", "Everyone travels", "Friday off", "Three days", "Best feeling", "Book tickets"],
        "Work from home": ["Pyjamas", "Wifi", "Cat on camera", "No commute", "Kitchen table", "You're on mute"],
        "Carpool": ["Share fuel", "Same route", "Waiting for one person", "Back seat", "Save money", "Wait downstairs"],
        "Notice period": ["Leaving soon", "Handover", "Countdown", "Two months", "Relaxed", "Last days"],
        "Office party": ["Dance floor", "December", "Dress up", "Photos", "Awkward boss", "Loud music"],
        "Offsite": ["Bus ride", "Team bonding", "Resort", "Group photo", "Games", "Out of town"],
        "Payday": ["End of the month", "Message from the bank", "Finally", "Rich for a day", "Everyone is happy", "Rent"],
    },
}

GENERIC_CLUES = [
    "Seen it today", "Very common here", "Depends on the day", "Could be better", "Everyone knows one",
    "Part of the job", "Monday feeling", "Hard to avoid", "Ask around", "Never on time", "Love it or hate it",
    "Happens a lot",
]


def bank(word: str) -> list[str]:
    for words in PACKS.values():
        if word in words:
            return words[word]
    return []
