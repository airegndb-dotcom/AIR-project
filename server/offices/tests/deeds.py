"""Full deeds with the right answers, for test_reader.py. Everything here is invented.

They are laid out as different writers do it: parties with home addresses first, then
earlier deeds, and the property in a schedule with its boundaries. An answer of "" means
that nothing right can be said, so the field must stay empty.
"""

SALE = (
    """DEED OF ABSOLUTE SALE

THIS DEED OF ABSOLUTE SALE is made and executed at Chennai on this the 9th day of
February 2026

BETWEEN

1. Mrs. K. SAMPLE DEVI, wife of Mr. T. Kannan, aged about 61 years, residing at Old No. 9,
New No. 31/2, Amman Koil Street, T. Nagar, Chennai - 600 017,
2. Mr. K. SAMPLE RAJ, son of Mr. T. Kannan, residing at Door No. 5/17, 4th Cross Street,
Nehru Nagar, Kottivakkam Village, Chennai - 600 041,
hereinafter called the VENDORS

AND

Mr. P. SAMPLE KUMAR, son of Mr. Pandian, residing at Flat No. F2, Second Floor, Rose
Apartments, No. 77, Lake View Road, West Mambalam, Chennai - 600 033, hereinafter called
the PURCHASER

WHEREAS the Vendors purchased the property by a Sale Deed dated 11/07/1996 registered as
Document No. 2207 of 1996, Book 1, Volume 310, pages 41 to 48 on the file of the Sub
Registrar of Saidapet;
AND WHEREAS by a Settlement Deed dated 03-02-2011 registered as Doc.No.918/2011 the share
of the father, an extent of 1,200 sq.ft, came to the first Vendor;

NOW THIS DEED WITNESSETH that in consideration of a sum of Rs. 98,40,000/- (Rupees Ninety
Eight Lakhs Forty Thousand only) the Vendors convey the property.

SCHEDULE OF PROPERTY

All that piece and parcel of land bearing Plot No. 6, Door No. 19, 3rd Main Road, Lakshmi
Nagar, Samplacheri Village, comprised in Survey No. 134/5A1, Patta No. 2214, as per patta
New Survey No. 134/5A1B, T.S. No. 45, Block No. 12, measuring an extent of 2,400 sq.ft
(East to West 40 feet, North to South 60 feet) together with a building having a built-up
area of 1,850 sq.ft. in the Ground Floor and First Floor, bounded on the
North by : 30 feet Road
South by : Plot No. 7 belonging to Mr. Raman
East by : Survey No. 133/2
West by : Plot No. 5
Situated within the Sub Registration District of Samplacheri.

IN WITNESS WHEREOF the Vendors have signed.

WITNESSES:
1. Mr. W. Sample, No. 3, Temple Street, Anna Nagar
""",
    {
        "nature": "Sale",
        "pr": "2207/1996, 918/2011",
        "village": "Samplacheri",
        "street": "3rd Main Road",
        "street2": "Lakshmi Nagar",
        "sno": "134/5A1B",
        "ts": "45",
        "extent": "2,400 sq.ft",
        "built": "1,850 sq.ft.",
        "floor": "Ground Floor and First Floor",
    },
)

SETTLEMENT = (
    """SETTLEMENT DEED

This Settlement Deed executed on 14th March 2026 by Mr. A. EXAMPLE, S/o. Mr. Arumugam,
residing at No. 12, Bharathi Street, Ganesh Nagar, Pallavaram, in favour of his daughter
Mrs. B. EXAMPLE, W/o. Mr. Babu, residing at No. 40/1, Gandhi Road, Tambaram.

The Settlor got the property under a Partition Deed registered as Document No. 45/1988 at
the Sub Registrar Office, Pallavaram. The market value is Rs. 60,00,000/-.

SCHEDULE

In Chengalpattu District, Tambaram Taluk, No. 88, Modelpakkam Village, vacant land in
Old Survey No. 112/3, New Survey No. 112/3A2, Plot No. 14 in the layout called Vinayaga
Colony, measuring 2 grounds and 1200 sq.ft and bounded on the North by Survey No. 112/1,
South by Gandhi Street, East by land in Survey No. 113 and West by 20 feet Road.

Signature of the Settlor
""",
    {
        "nature": "Settlement",
        "pr": "45/1988",
        "village": "Modelpakkam",
        "street2": "Vinayaga Colony",
        "sno": "112/3A2",
        "extent": "2 grounds and 1200 sq.ft",
    },
)

RELEASE = (
    """                         DEED OF RELEASE

This Deed of Release is made on 20-01-2026 between

(1) Mrs. C. SPECIMEN, residing at Plot 7, Sixth Avenue, Ashok Nagar, Chennai 83, and
(2) Mr. D. SPECIMEN, residing at 21, Station Road, Perambur Village, Chennai 11 (RELEASORS)
and Mr. E. SPECIMEN, residing at 5, Temple Avenue, Srinagar Colony, Chennai 15 (RELEASEE).

The parties are the children of late Mr. F. Specimen, who bought the flat by this sale deed
Document No. 3010 of 2004, SRO Adyar. The Releasors release their 2/3 share for love and
affection.

                         SCHEDULE "A" PROPERTY
Land in T.S. No. 14/2, Block No. 7, Fifth Street, Kaveri Nagar, Mathiripet Village,
measuring 9,600 sq.ft, with the building named Blue Towers.
North : T.S. No. 14/1      South : Fourth Street
East  : T.S. No. 15        West  : Corporation Road

                         SCHEDULE "B" PROPERTY
Undivided share of 480 sq.ft out of 9,600 sq.ft in the Schedule A land, with Flat No. B-304
in the Third Floor having a super built-up area of 1,150 sq.ft and one car park.

In witness whereof the parties have signed this deed.
""",
    {
        "nature": "Release",
        "pr": "3010/2004",
        "village": "Mathiripet",
        "street": "Fifth Street",
        "street2": "Kaveri Nagar",
        "ts": "14/2",
        "extent": "480 sq.ft",
        "built": "1,150 sq.ft",
        "floor": "Flat No. B-304, Third Floor",
    },
)

PARTITION = (
    """PARTITION DEED

THIS DEED OF PARTITION made on 2nd April 2026 among
1. G. TRIAL, residing at 8, Mettu Street, Old Village, Avadi
2. H. TRIAL, residing at 9, Pudu Street, Ambattur
3. I. TRIAL, residing at 14, Kamaraj Nagar 2nd Street, Avadi

WHEREAS the parties own lands inherited from their father, who had bought them under
Document Nos. 551/1971 and 552/1971.

SCHEDULE A
(whole of the family property)
Survey No. 61/1 an extent of 1 acre 25 cents and Survey No. 62/4 an extent of 75 cents,
Thoppur Village, Ponneri Taluk.

SCHEDULE B
(allotted to the first party)
Survey No. 61/1 an extent of 1 acre 25 cents, Thoppur Village.
Bounded on the North by Survey No. 60, on the South by Channel, on the East by Survey No.
62/4 and on the West by Kovilpadi Village boundary.

SCHEDULE C
(allotted to the second and third parties)
Survey No. 62/4 an extent of 75 cents, Thoppur Village.

IN WITNESS WHEREOF the parties have set their hands.
""",
    {
        "nature": "Partition",
        "pr": "551/1971, 552/1971",
        "village": "Thoppur",
        "sno": ("61/1", "61/1, 62/4"),
        "extent": "1 acre 25 cents",
    },
)

LEASE = (
    """LEASE DEED

THIS LEASE DEED IS MADE ON 1ST JUNE 2026 BETWEEN M/S. PATTERN ESTATES, NO. 100, MOUNT ROAD,
GUINDY, CHENNAI 32 (LESSOR) AND M/S. PATTERN FOODS, NO. 4, HARBOUR STREET, GEORGE TOWN,
CHENNAI 1 (LESSEE).

THE LEASE IS FOR 5 YEARS. THE RENT IS RS. 45/- PER SQ.FT., IN ALL RS. 67,500/- EACH MONTH.
THE ADVANCE IS RS. 4,00,000/-.

SCHEDULE OF THE PREMISES

ALL THAT SHOP ON THE GROUND FLOOR OF THE BUILDING AT NO. 23/7, NORTH USMAN ROAD, KALAIMAGAL
NAGAR, MAADHIRI NAGAR VILLAGE, IN T.S.NO. 7821/2, HAVING A BUILT UP AREA OF 1,500 SQ. FT.
AND BOUNDED ON THE:
NORTH : SOUTH USMAN ROAD
SOUTH : PASSAGE
EAST : SHOP NO. 24 OF 900 SQ. FT.
WEST : STAIRS

SIGNED BY THE LESSOR
""",
    {
        "nature": "Lease",
        "village": "MAADHIRI NAGAR",
        "street": "NORTH USMAN ROAD",
        "street2": "KALAIMAGAL NAGAR",
        "ts": "7821/2",
        "built": "1,500 SQ. FT.",
        "floor": "GROUND FLOOR",
    },
)

MORTGAGE = (
    """MEMORANDUM OF DEPOSIT OF TITLE DEEDS

Memorandum made on 11.05.2026 by Mr. J. DUMMY, residing at No. 2, Thiru Vi Ka Street,
Rajaji Nagar, Villupakkam Village (BORROWER) with EXAMPLE BANK, Main Road Branch.

The Borrower has deposited the title deeds as security for a loan of Rs. 35,00,000/-.

LIST OF DOCUMENTS
1. Sale Deed Document No. 1181/2015 dated 04.06.2015
2. Patta No. 501 for Survey No. 9/9

DETAILS OF THE PROPERTY
Village\tPudumaadhiri
Taluk\tAlandur
Survey No.\t88/1A
Extent\t1,20,000 sq.ft
Street Name\tCanal Bank Road
North\tSurvey No. 88/2
South\tSurvey No. 89, Keelur Village
East\tNala Street
West\tSurvey No. 87

Signature of the Borrower
""",
    {
        "nature": "Deposit Of Title Deeds",
        "pr": "1181/2015",
        "village": "Pudumaadhiri",
        "street": "Canal Bank Road",
        "sno": "88/1A",
        "extent": "1,20,000 sq.ft",
    },
)

POWER = (
    """GENERAL POWER OF ATTORNEY

KNOW ALL MEN BY THESE PRESENTS that I, Mr. L. PROXY, residing at 6, Beach Road, Kasturba
Nagar, Adyar, appoint Mr. M. PROXY, residing at 17, College Road, Nungambakkam Village, as
my agent to sign this sale deed or any gift deed, to receive the price and to give receipt.

I own the land under Document No. 777/1999 of the Sub Registrar, Thiruporur.

SCHEDULE OF PROPERTY
Dry land in Survey Nos. 12/1 to 12/5, Navamaadhiri Village, Thiruporur Taluk, measuring
0-12-50 hectares.
Boundaries:
To the North of Survey No. 13
To the South of Survey No. 11/2 of extent 3 acres
To the East of Kelambakkam Road
To the West of Survey No. 14

Signature of the Principal
""",
    {
        "nature": "Power of Attorney",
        "pr": "777/1999",
        "village": "Navamaadhiri",
        "sno": "12/1 to 12/5",
        "extent": "0-12-50 hectares",
    },
)

RECTIFICATION = (
    """RECTIFICATION DEED

This Rectification Deed made on 30/04/2026 by Mr. N. MOCK, residing at 11, Raja Street,
Bose Nagar, Porur Village, in favour of Mr. O. MOCK, residing at 3, Kulakkarai Street,
Kovur Village.

By this sale deed registered as Document No. 45/2021 the property was sold. In the schedule
of that deed the survey number was wrongly typed as Survey No. 40/1 and has to be read as
Survey No. 41/1.

SCHEDULE OF PROPERTY (as corrected)
Plot No. 3, Bharathidasan Salai, Theni Garden Layout, Vaaimai Village, Survey No. 41/1,
extent 3 grounds 450 sq.ft.
North by : Plot No. 2, Survey No. 40/2
South by : Mullai Street
East by : Plot No. 9
West by : Bharathidasan Salai

IN WITNESS WHEREOF
""",
    {
        "nature": "Rectification",
        "pr": "45/2021",
        "village": "Vaaimai",
        "street": "Bharathidasan Salai",
        "street2": "Theni Garden Layout",
        "sno": "41/1",
        "extent": "3 grounds 450 sq.ft",
    },
)

CANCELLATION = (
    """DEED OF CANCELLATION OF SALE DEED

This Deed of Cancellation is made on 2.2.2026 by Mr. Q. FAKE, No. 1, Hill Street, Vadapalani
Village and Mr. R. FAKE, No. 2, Dale Street, K.K. Nagar. This sale deed, Document No. 12 of
2020, is cancelled, as the price was not paid. Its property was not handed over.

Signatures
""",
    {"nature": "Cancellation", "pr": "12/2020"},
)

AGREEMENT = (
    """AGREEMENT FOR SALE

1. SELLER   : Mr. S. TEST, 24, Pillai Street, Shanthi Colony, Moolakadai Village
2. BUYER    : Mr. T. TEST, 25, Mudali Street, Triplicane
3. PRICE    : Rs. 51,00,000/-   ADVANCE : Rs. 5,00,000/-
The Seller got the property by this sale deed Document No. 4/2011 and Doc No. 5 of 2011.

DESCRIPTION OF PROPERTY
House at New No. 8, Old No. 3, Kumaran Street, Parisothanai Village, S. No. 5/12,
land of 1 ground 1,157 sq.ft, with a ground floor of 700 sq.ft built-up.
Four boundaries: North by S.No. 5/11; South by Kumaran Street; East by S.No. 5/13 and
West by Murugan Street.
""",
    {
        "nature": "Agreement for Sale",
        "pr": "4/2011, 5/2011",
        "village": "Parisothanai",
        "street": "Kumaran Street",
        "sno": "5/12",
        "extent": "1 ground 1,157 sq.ft",
        "built": "700 sq.ft",
        "floor": "ground floor",
    },
)

TAMIL_SALE = (
    """கிரயப் பத்திரம்

2026ஆம் ஆண்டு மார்ச் மாதம் 5ஆம் தேதி சென்னை, மேற்கு மாம்பலம், பிள்ளையார் கோயில் தெரு,
காந்தி நகர், கதவு எண் 12-ல் வசிக்கும் திரு. கண்ணன் மகன் மாதிரி ராஜா (1),
கோட்டூர் கிராமம், பாரதி தெரு, கதவு எண் 8-ல் வசிக்கும் மாதிரி ராணி (2) ஆகிய நாங்கள்
அண்ணா நகர், இரண்டாவது அவென்யூ சாலை, கதவு எண் 44-ல் வசிக்கும் மாதிரி குமார் அவர்களுக்கு
எழுதிக் கொடுத்த சுத்தக் கிரயப் பத்திரம் என்னவென்றால்,
எங்களுக்கு 1998ஆம் ஆண்டு ஆவண எண் 1456/1998 மூலம் 1,200 சதுர அடி பாத்தியப்பட்டது.

சொத்து விவரம்
செங்கல்பட்டு மாவட்டம், தாம்பரம் வட்டம், மாதிரிபாக்கம் கிராமம், லட்சுமி நகர், மூன்றாவது தெரு,
பழைய சர்வே எண் 112/3, புதிய சர்வே எண் 112/3A2, மனை எண் 14,
2 கிரவுண்டு 1,200 சதுர அடி நிலமும் அதில் உள்ள கட்டிடம் 850 சதுர அடி தரை தளம்.
இதற்கு நான்கெல்லை:
வடக்கு: சர்வே எண் 111/2
தெற்கு: கம்பர் தெரு
கிழக்கு: மேலூர் கிராமம் எல்லை
மேற்கு: மனை எண் 13

சாட்சிகள்
1. மாதிரி சாட்சி, வள்ளுவர் தெரு
""",
    {
        "nature": "Sale",
        "pr": "1456/1998",
        "village": "மாதிரிபாக்கம்",
        "street": "மூன்றாவது தெரு",
        "street2": "லட்சுமி நகர்",
        "sno": "112/3A2",
        "extent": "2 கிரவுண்டு 1,200 சதுர அடி",
        "built": "850 சதுர அடி",
        "floor": "தரை தளம்",
    },
)

TAMIL_SETTLEMENT = (
    """தான செட்டில்மெண்ட் பத்திரம்

சேலையூர் கிராமம், கம்பர் தெரு, 5ஆம் எண் வீட்டில் வசிக்கும் மாதிரி அம்மாள் ஆகிய நான் என் மகன்
பெருங்குடி கிராமம், வள்ளலார் நகர், 9ஆம் எண் வீட்டில் வசிக்கும் மாதிரி வேலனுக்கு எழுதிக் கொடுத்தது.
ஆவண எண் 88/1979 கிரயப் பத்திரம் மூலம் எனக்குக் கிடைத்தது.

சொத்தின் விவரம்
காஞ்சிபுரம் மாவட்டம், எடுத்துக்காட்டூர் கிராமம், நஞ்சை புல எண் 45/2, 45/3,
விஸ்தீரணம் 1 ஏக்கர் 25 சென்ட். இதற்கு எல்லை சர்வே எண் 44க்கு தெற்கு,
சர்வே எண் 46/1க்கு வடக்கு, ஏரிக்கரை சாலைக்கு கிழக்கு, வாய்க்காலுக்கு மேற்கு.

இப்படிக்கு
""",
    {
        "nature": "Settlement",
        "pr": "88/1979",
        "village": "எடுத்துக்காட்டூர்",
        "sno": "45/2, 45/3",
        "extent": "1 ஏக்கர் 25 சென்ட்",
    },
)

TAMIL_LEASE = (
    """குத்தகைப் பத்திரம்

சென்னை, தியாகராய நகர், பாண்டி சாலை, 100ஆம் எண்ணில் உள்ள மாதிரி நிறுவனம் (குத்தகைக்கு விடுபவர்)
மற்றும் ஆலந்தூர் கிராமம், மடுவின்கரை தெரு, 3ஆம் எண்ணில் வசிக்கும் மாதிரி செல்வி (குத்தகைதாரர்).
மாத வாடகை ரூ. 15,000. முன்பணம் ரூ. 1,00,000.

ஷெட்யூல்
உதாரணப்பட்டி கிராமம், காமராஜர் சாலை, நகர அளவை எண் 21/6, முதல் தளம், கட்டிட பரப்பு 700 சதுர அடி.
வடக்கில் நகர அளவை எண் 21/5, தெற்கில் பூங்கா தெரு, கிழக்கில் காலி மனை 900 சதுர அடி,
மேற்கில் நகர அளவை எண் 22.

சாட்சிகள்
""",
    {
        "nature": "Lease",
        "village": "உதாரணப்பட்டி",
        "street": "காமராஜர் சாலை",
        "ts": "21/6",
        "built": "700 சதுர அடி",
        "floor": "முதல் தளம்",
    },
)

DEEDS = {
    name.lower().replace("_", " "): deed
    for name, deed in list(globals().items())
    if name.isupper()
}
# Written after the rules, to see what those had missed.
DEEDS |= {
"form in capitals":("""TAMIL NADU REGISTRATION
SALE DEED
SELLER DETAILS
Name: Mrs. U. EXAMPLE
Address: 12, Hospital Road, Sakthi Nagar, Perungalathur Village
BUYER DETAILS
Name: Mr. V. EXAMPLE
Address: 77/1, Canal Street, Kolathur Village
Previous document: Document No. 5521/2003

SCHEDULE OF PROPERTY: All that piece of land and house at Door No. 4, Old Trunk Road, Selva
Nagar Extension, Kattupuram Village, Tambaram Taluk, bearing S.No. 201/4B2 and T.S. No. 9,
of the extent of 1,800 square feet or thereabouts, with a building of 950 square feet, and
bounded on the north by the land of Mr. W, on the east by S.No. 202, on the south by
Vaikunda Street and on the west by Uppu Lane.
The property lies within the Kattupuram Panchayat limits.

VENDORS                          PURCHASER
""",dict(nature="Sale",pr="5521/2003",village="Kattupuram",street="Old Trunk Road",street2="Selva Nagar Extension",sno="201/4B2",ts="9",extent="1,800 square feet",built="950 square feet")),
"sides measured":("""SETTLEMENT DEED
This deed of settlement is executed on 5-5-2026 by Mrs. X. MODEL, W/o. Mr. Y. Model, No. 4, Ponni Street, Velan Nagar, Chrompet
to and in favour of Mr. Z. MODEL residing at the same address.
Schedule of Property
Plot No. 31 in S.F.No. 77/2 Part, Vallalar Avenue, Karumbakkam Village, Vandalur Taluk
BOUNDARIES
North : Plot No. 30
South : Plot No. 32
East  : S.F.No. 78/1
West  : Vallalar Avenue
MEASUREMENTS
North side 40 feet
South side 40 feet
East side 60 feet
West side 60 feet
In all 2,400 sq.ft. (1 ground)
Settlor
""",dict(nature="Settlement",village="Karumbakkam",street="Vallalar Avenue",sno="77/2 Part",extent="2,400 sq.ft.")),
"gift with two villages":("""DEED OF GIFT
Mr. A. SAMPLE, son of B. Sample, 9, Fort Road, Vellore gifts to C. SAMPLE, daughter of A. Sample, 10, Fort Road, Vellore.
Description of the Property
Item No. 1
Survey No. 5/1 of Mel Mathur Village, measuring 1 acre 10 cents.
North of Survey No. 4, South of the Channel, East of Survey No. 6/1 and West of the land belonging to Kannan.
Item No. 2
Survey No. 18/7 of Keel Mathur Village, measuring 40 cents.
Witnesses
""",dict(nature="Gift",village="Mel Mathur",sno="5/1",extent="1 acre 10 cents")),
"power without a schedule":("""SPECIAL POWER OF ATTORNEY
I, D. SAMPLE, wife of E. Sample, residing at No. 3, Nethaji Street, Indira Nagar, Salem do appoint
Mr. F. SAMPLE, No. 5, Kamban Street, Anna Colony, Salem to present the document at the Sub Registrar Office.
The document was executed by me on 3.3.2026.
""",dict(nature="Power of Attorney")),
"lost spaces":("""DEEDOFSALE
1.Mr.G.SAMPLE,residingatNo.5,ThambiStreet,PeriyarNagar,Avadi
SCHEDULEOFPROPERTY
SurveyNo.99/1A,  Example Street, Selaipuram Village
Extent:1500sq.ft
Northby:SurveyNo.99/2
Southby:Road
INWITNESSWHEREOF
""",dict(nature="Sale",village="Selaipuram",street="Example Street",sno="99/1A",extent="1500sq.ft")),
"exchange of two":("""DEED OF EXCHANGE
This Deed of Exchange made on 1.1.2026 between H. SAMPLE, D/o. I. Sample, No. 1, South Street, Karur and J. SAMPLE, S/o. K. Sample, No. 2, North Street, Karur.
SCHEDULE - A
(Property of the first party)
R.S. No. 14/3 (old S.No. 114), Thottiyam Village, vacant site of 5½ cents, Pattu Lane.
SCHEDULE - B
(Property of the second party)
R.S. No. 19/3, Thottiyam Village, vacant site of 5 cents.
SCHEDULE OF PAYMENT
Rs. 50,000 by cheque from the branch at Broad Street, Karur
""",dict(nature="Exchange",village="Thottiyam",street="Pattu Lane",sno="14/3",extent="5½ cents")),
"flat":("""ABSOLUTE SALE DEED
BETWEEN M/s. LMN SAMPLE BUILDERS, office at 3rd Floor, 200, Anna Salai, Chennai AND Mr. O. SAMPLE, 6, Kutchery Road, Mylapore Village
The Vendor built flats on the land under Doc. Nos. 100, 101 and 102 of 2019.
SCHEDULE "A"
Land of 4 grounds 1,800 sq.ft in T.S. Nos. 31, 32 and 33, Sannathi Street, Kottur Gardens Colony, Thiruvanam Village
SCHEDULE "B"
588 sq.ft undivided share in the Schedule A property
SCHEDULE "C"
Flat No. 2C on the Second Floor, "Sample Nest", with a plinth area of 1,275 sq.ft including common area
SIGNED AND DELIVERED
""",dict(nature="Sale",pr="100/2019, 101/2019, 102/2019",village="Thiruvanam",street="Sannathi Street",street2="Kottur Gardens Colony",ts="31, 32 and 33",extent="588 sq.ft",built="1,275 sq.ft",floor="Flat No. 2C, Second Floor")),
"tamil release":("""விடுதலைப் பத்திரம்
மதுரை, வடக்கு மாசி வீதி, 5ஆம் எண் வீட்டில் வசிக்கும் மாதிரி கண்ணன், க/பெ இல்லை, மற்றும் மேலூர் கிராமம், பெரியார் நகர், மாதிரி மாலா ஆகியோர் எழுதிக் கொடுத்தது.
சொத்து விபரம்
மதுரை மாவட்டம், மேலூர் வட்டம், சோதனைப்பட்டி கிராமம், தெற்கு மாட வீதி, சர்வே எண் 77/2B.
வடபுறம்: சர்வே எண் 77/1
தென்புறம்: நடுத் தெரு
கீழ்புறம்: காலி மனை 3 சென்ட்
மேல்புறம்: சர்வே எண் 78
மொத்த விஸ்தீரணம் 5½ சென்ட்
இப்படிக்கு
""",dict(nature="Release",village="சோதனைப்பட்டி",street="தெற்கு மாட வீதி",sno="77/2B",extent="5½ சென்ட்")),
"tamil agreement":("""கிரய ஒப்பந்தம்
1. திரு. மாதிரி முருகன், த/பெ மாதிரி வேல், திருச்சி, கிழக்கு சித்திரை வீதி
2. மாதிரி வள்ளி, க/பெ மாதிரி சேகர், வயலூர் கிராமம், வயலூர் சாலை
பத்திர எண் 321/2005 கிரயப் பத்திரம்
அட்டவணை
திருவெறும்பூர் வட்டம், காட்டுமாதிரி கிராமம், பாரதிதாசன் நகர், மேற்கு கடற்கரை சாலை, புல எண்கள் 5/1, 5/2 மற்றும் 5/3, 0.12.50 ஹெக்டேர்.
எல்லைகள்: வடக்கில் புல எண் 6, தெற்கில் காவேரி தெரு, கிழக்கில் கீழூர் கிராமம், மேற்கில் புல எண் 4.
சாட்சி
""",dict(nature="Agreement for Sale",pr="321/2005",village="காட்டுமாதிரி",street="மேற்கு கடற்கரை சாலை",street2="பாரதிதாசன் நகர்",sno="5/1, 5/2 மற்றும் 5/3",extent="0.12.50 ஹெக்டேர்")),
"mortgage prose":("""SIMPLE MORTGAGE DEED
THIS DEED OF SIMPLE MORTGAGE executed at Coimbatore on 6th June 2026 by Thiru P. INVENTED, S/o. Q. Invented,
residing at 14/2, Oppanakkara Street, Ram Nagar, Coimbatore (hereinafter the MORTGAGOR) to INVENTED FINANCE LTD,
a company with its branch at 90, Cross Cut Road, Gandhipuram.
The Mortgagor bought the property by a sale deed registered as Document No. 8012/2012 of SRO Gandhipuram.
SCHEDULE OF THE PROPERTY HEREBY MORTGAGED
In Coimbatore Registration District, Singanallur Sub Registration District, in Uppilipudur Village,
in S.F.No. 312/1B, an extent of 5 cents and 200 sq.ft with a house bearing Door No. 7/11, Thottam Road,
Sri Lakshmi Nagar, within the following boundaries: East of the house of R. Invented in S.F.No. 312/1A,
West of Pallivasal Street, North of the site sold to S. Invented of Neelambur Village, South of the
20 feet wide layout road, together with the right to use the Common Well Road.
In witness whereof
""",dict(nature="Mortgage",pr="8012/2012",village="Uppilipudur",street="Thottam Road",street2="Sri Lakshmi Nagar",sno="312/1B",extent="5 cents and 200 sq.ft")),
"lease with annexure":("""LEASE AGREEMENT
This Lease Agreement is entered into on 01/07/2026 between T. INVENTED, D/o U. Invented, 8, Race Course Road, Madurai and V. INVENTED, 15, Town Hall Road, Madurai.
1. The Lessor lets out the premises described in the Schedule for 11 months.
2. The rent is Rs. 22,000 per month and the advance is Rs. 1,00,000.
SCHEDULE OF PREMISES
First Floor of Door No. 16B, Chinna Chokkikulam Street, Madurai, measuring 1,050 sq.ft with one car park
ANNEXURE
Fans 4, lights 8, made at Industrial Estate Road, 300 sq.ft carpet
""",dict(nature="Lease",street="Chinna Chokkikulam Street",extent="1,050 sq.ft",floor="First Floor")),
"partition with table":("""DEED OF PARTITION
Between W. INVENTED and X. INVENTED, sons of late Y. Invented, 4, Big Bazaar Street, Trichy
DETAILS OF THE SCHEDULE PROPERTY
Survey No.\tExtent\tVillage
101/2\t2 acres 10 cents\tManapudur
101/3\t50 cents\tManapudur
Signature
""",dict(nature="Partition",extent="2 acres 10 cents")),
"corrected schedule":("""DEED OF RECTIFICATION
This deed rectifies the Sale Deed, Document No. 71/2024, executed by Z. INVENTED, 6, Clive Road, Kilpauk.
SCHEDULE OF PROPERTY (as wrongly given earlier)
Survey No. 9/1, Kizhakku Village, extent 900 sq.ft, Ponmudi Street
CORRECT SCHEDULE OF PROPERTY
Survey No. 9/7, Merku Village, extent 990 sq.ft, Ponmudi 2nd Street
Witness
""",dict(nature="Rectification",pr="71/2024",village="Merku",street="Ponmudi 2nd Street",sno="9/7",extent="990 sq.ft")),
"office page":("""Document details
TP/100000055/2026
Nature of Document\tRelease
Registration Village\tVadamaadhiri
Street Name\tEzhil Street
Survey No.\t18/2, 18/3
Extent\t4 cents
Claimant\tMrs. INVENTED, 5, Muthu Street, Kosapet Village
""",dict(nature="Release",village="Vadamaadhiri",street="Ezhil Street",sno="18/2, 18/3",extent="4 cents")),
"reversed boundaries":("""SALE DEED
This sale deed is made by A1 INVENTED residing at Kamala Street, Theni.
SCHEDULE
House site in Natham Survey No. 455/12, Odaipatti Village, bounded by Survey No. 455/11 on the North, Survey No. 455/13 on the South, Pillaiyar Street on the East and the house of Mr. B1 on the West, measuring 36 feet by 50 feet, total 1,800 sq.ft.
""",dict(nature="Sale",village="Odaipatti",sno="455/12",extent="1,800 sq.ft.")),
"tamil partition":("""பாகப்பிரிவினைப் பத்திரம்
மாதிரி செல்வம், மாதிரி முத்து ஆகிய நாங்கள், கீழத் தெரு, ஊத்துக்குளி கிராமத்தில் வசிக்கும் சகோதரர்கள் செய்து கொண்டது.
தந்தைக்கு ஆவண எண் 77/1965, 78/1965 மூலம் கிடைத்த சொத்து.
அ ஷெட்யூல்
உதாரணபாளையம் கிராமம், சர்வே எண் 10/1, 2 ஏக்கர் 50 சென்ட் புன்செய் நிலம்.
ஆ ஷெட்யூல்
உதாரணபாளையம் கிராமம், சர்வே எண் 10/2, 1 ஏக்கர் 5 சென்ட் நிலம், கிணற்றுடன். இதற்கு எல்லை: சர்வே எண் 11க்கு கிழக்கு, வண்டிப்பாதைக்கு வடக்கு, மேலக்கோட்டை கிராமத்துக்கு மேற்கு, வாய்க்கால் சாலைக்கு தெற்கு.
சாட்சிகள்
""",dict(nature="Partition",pr="77/1965, 78/1965",village="உதாரணபாளையம்",sno="10/1",extent="2 ஏக்கர் 50 சென்ட்")),
}
# Written by other hands' habits: farm land, a share of a flat, several items, forms.
DEEDS |= {
"farm sale": ("""SALE DEED
Sale deed for Rs. 11,40,000/- executed this 22nd day of the month of January 2026 by Sri. Veluchamy, son of Ramasamy Naicker, farmer, aged 66, living at Door No. 2/17, Kaliamman Kovil Street, Pudhupatti Village, Natham Taluk, in favour of Sri. Chinnaraj, son of Perumal, aged 48, living at 1/99, North Street, Sirugudi Village.
The property described below was purchased by me on 06.09.1994 as per document No.1922/1994 of Natham Sub Registry and I am in possession and enjoyment of the same.
DESCRIPTION OF PROPERTY
Dindigul Regn. District, Natham Sub Regn. District, Natham Taluk, Kottaiyur Village,
Patta No. 811, S.No. 318/4A, dry, hectare 1.02.00, equal to acres 2.52, assessment Rs. 3.10, in this on the southern side acre 1.26 cents, for which boundaries:
to the North of the land of Mookan in S.No. 319,
to the South of the remaining land,
to the West of the Natham - Kottampatti Main Road,
to the East of S.No. 317.
Within these acre 1.26 cents with the right to draw water from the common well in S.No. 318/3.
Vendor's signature
""", {'nature': 'Sale', 'pr': '1922/1994', 'village': 'Kottaiyur', 'sno': '318/4A', 'extent': 'acre 1.26 cents'}),
"flat UDS prose": ("""DEED OF SALE OF APARTMENT
This deed made at Chennai on the 17th April, 2026 by (1) Mrs. Nalini Sekar, w/o Mr. Sekar and (2) Mr. Vignesh Sekar, s/o Mr. Sekar, both residing at 18, Habibullah Road, T. Nagar, Chennai 17 (the Sellers) to Ms. Aparna Iyer, d/o Mr. Ganesh Iyer, residing at 402, Lake Towers, Velachery Main Road, Chennai 42 (the Buyer).
The Sellers are the owners under the Sale Deed registered as No. 4410 of 2013 at the office of the Sub Registrar, Kodambakkam.
SCHEDULE 'A' (WHOLE LAND)
Land of 5 grounds and 1,310 sq.ft or thereabouts at New No. 27, Old No. 13, Fourth Avenue, Ashok Nagar, Chennai 600 083, in T.S. No. 61, Block No. 44, Kodambakkam Village, Egmore-Nungambakkam Taluk.
SCHEDULE 'B' (SHARE SOLD)
1/18th undivided share, being 740 sq.ft, in the land in Schedule A.
SCHEDULE 'C' (APARTMENT)
Apartment No. 3-C on the third floor of "Vasantham", 1,415 sq.ft super built-up area, and covered car park No. 9.
Both parties sign below.
""", {'nature': 'Sale', 'pr': '4410/2013', 'village': 'Kodambakkam', 'street': 'Fourth Avenue', 'street2': 'Ashok Nagar', 'ts': '61', 'extent': '740 sq.ft', 'built': '1,415 sq.ft', 'floor': 'third floor'}),
"three items": ("""DEED OF SETTLEMENT
I, Smt. Saradha, wife of late Natesan, residing at East Car Street, Sirkazhi, settle the undermentioned three items on my son Sri. Gopinath residing with me. Value of the items Rs. 23,00,000/-. I got them by the partition deed No. 88/1977.
SCHEDULE
Nagapattinam District, Sirkazhi Taluk, Vaitheeswaran Sub Registration District, Thenpathi Village
(1) R.S. No. 140/2, wet land, 0.42 acre
East: R.S. No. 141; West: channel; North: R.S. No. 139; South: Pillai's land
(2) R.S. No. 152/7, wet land, 0.60 acre
East: road; West: R.S. No. 151; North: R.S. No. 150; South: channel
(3) R.S. No. 160/1B, house site, 6 cents
East: Agraharam Street; West: garden; North: house of Ramu; South: temple
Settlor
""", {'nature': 'Settlement', 'pr': '88/1977', 'village': 'Thenpathi', 'sno': '140/2', 'extent': '0.42 acre'}),
"tamil farm": ("""கிரயப்பத்திரம்
2026 ஆம் வருடம் பிப்ரவரி மாதம் 11 ஆம் தேதி, ஈரோடு மாவட்டம், பவானி வட்டம், குறிச்சி கிராமம், மேட்டுத் தெருவில் இருக்கும் சின்னப்ப கவுண்டர் குமாரர் பழனிசாமிக்கு, அந்தியூர் வட்டம், அத்தாணி கிராமம், கடை வீதியில் இருக்கும் நாச்சிமுத்து குமாரர் ராமசாமி எழுதிக் கொடுத்த கிரயப்பத்திரம்.
இந்தச் சொத்து எனக்கு அந்தியூர் சார்பதிவாளர் அலுவலகம் 1987 ஆம் ஆண்டு 1320 ஆம் எண் பத்திரப்படி பாத்தியமானது.
சொத்து விபரம்
ஈரோடு பதிவு மாவட்டம், அந்தியூர் சார்பதிவு மாவட்டம், அந்தியூர் வட்டம், பிரம்மதேசம் கிராமம், க.ச. 212/1 நெ. புஞ்சை ஏக்கர் 3.40, இதில் வடபுறம் ஏக்கர் 1.70 சென்ட் பூமிக்கு எல்லை:
குமாரசாமி பூமிக்கு தெற்கு
வண்டித்தடத்துக்கு மேற்கு
மீதி பூமிக்கு வடக்கு
க.ச. 213 நெ. பூமிக்கு கிழக்கு
இதற்குள்பட்ட ஏக்கர் 1.70 சென்ட் பூமியும் கிணற்றில் பாதி பாத்தியமும்.
சாட்சிகள்
""", {'nature': 'Sale', 'pr': '1320/1987', 'village': 'பிரம்மதேசம்', 'sno': '212/1', 'extent': 'ஏக்கர் 1.70 சென்ட்'}),
"bank form": ("""MEMORANDUM RECORDING DEPOSIT OF TITLE DEEDS
Borrower: Mr. Sheik Dawood, S/o Mr. Ibrahim, 11-A, Kamaraj Road, Village Singanallur, Coimbatore 641 005
Lender: Sample Cooperative Bank, Trichy Road Branch
Loan: Rs. 18,00,000/-
Deeds deposited: (a) Sale deed dated 14-12-2020, Doc. No. 7044/2020, SRO Singanallur (b) Approved plan
PROPERTY DETAILS
Door No.: 56/3
Street: Marutham Street
Locality: Sri Devi Nagar
Village: Sowripalayam
Survey No.: 409/2C
Land extent: 2.75 cents
Building: 1,020 sq.ft, ground floor
Boundaries: N - Plot 12, S - Plot 10, E - Marutham Street, W - S.No. 408
Date: 03-03-2026
""", {'nature': 'Deposit Of Title Deeds', 'pr': '7044/2020', 'village': 'Sowripalayam', 'street': 'Marutham Street', 'sno': '409/2C', 'extent': '2.75 cents', 'built': '1,020 sq.ft', 'floor': 'ground floor'}),
"release caps": ("""RELEASE DEED

THIS RELEASE DEED EXECUTED ON 09TH MARCH 2026 BY SMT. REVATHI, D/O. LATE MUTHU, RESIDING AT NO.4, KAMBAR STREET, PERIYAR NAGAR, VILLUPURAM (RELEASOR) IN FAVOUR OF SRI. MOHAN, S/O. LATE MUTHU, RESIDING AT NO.4, KAMBAR STREET, PERIYAR NAGAR, VILLUPURAM (RELEASEE).
THE PROPERTY WAS PURCHASED BY OUR FATHER UNDER SALE DEED REGISTERED AS DOC.NO.2671/1983 AT SRO VILLUPURAM.

SCHEDULE OF PROPERTY

VILLUPURAM DISTRICT, VILLUPURAM TALUK, SALAMEDU VILLAGE, OLD S.NO.72/3, NEW S.NO.72/3D, PLOT NO.18, THIRU VI KA STREET, AN EXTENT OF 1 GROUND 600 SQ.FT WITH HOUSE.
ON THE EAST BY PLOT NO.19, ON THE WEST BY PLOT NO.17, ON THE NORTH BY S.NO.71, ON THE SOUTH BY THIRU VI KA STREET.

MY 1/4 SHARE ALONE IS RELEASED.
""", {'nature': 'Release', 'pr': '2671/1983', 'village': 'SALAMEDU', 'street': 'THIRU VI KA STREET', 'sno': '72/3D', 'extent': '1 GROUND 600 SQ.FT'}),
"tamil house lease": ("""வாடகை ஒப்பந்தப் பத்திரம்
வீட்டு உரிமையாளர்: திருமதி. கோமதி, க/பெ சங்கர், 23, வ.உ.சி. தெரு, தூத்துக்குடி
வாடகைதாரர்: திரு. ஜான், த/பெ பீட்டர், 7, கடற்கரை சாலை, தூத்துக்குடி
வாடகை மாதம் ரூ. 9,500. முன்பணம் ரூ. 50,000. காலம் 11 மாதங்கள்.
சொத்து விவரம்
தூத்துக்குடி நகரம், மீளவிட்டான் கிராமம், பிரையண்ட் நகர், நான்காவது தெரு, கதவு எண் 41, முதல் தளம், 650 சதுர அடி கட்டிடம்.
இரு தரப்பினரும் சம்மதித்து கையொப்பம் இட்டனர்.
""", {'village': 'மீளவிட்டான்', 'street': 'நான்காவது தெரு', 'street2': 'பிரையண்ட் நகர்', 'built': '650 சதுர அடி', 'floor': 'முதல் தளம்'}),
"gift, layout plot": ("""GIFT SETTLEMENT DEED
Dated 25-02-2026
DONOR   Mr. Krishnan Unni, S/o Mr. Raman Unni, Plot 5, Teachers Colony, Hosur Village
DONEE   Mrs. Divya Unni, D/o Mr. Krishnan Unni, same address
The donor owns the plot by virtue of Sale Deed bearing Doc No. 515 of 2008, Hosur.
Schedule of Property
Plot No. 88 (East facing) in the approved layout "Green Meadows", D.T.C.P. No. 45/2006, formed in Survey Nos. 21/1, 21/2 and 22/5, Moranapalli Village, Hosur Taluk.
North to South: 30 feet; East to West: 50 feet; Total: 1500 Square feet or 139.35 Square metres
Bounded by: East - 30 feet Road, West - Plot No. 95, North - Plot No. 87, South - Plot No. 89
Witnesses
""", {'nature': 'Gift Settlement Deed', 'pr': '515/2008', 'village': 'Moranapalli', 'sno': '21/1, 21/2 and 22/5', 'extent': '1500 Square feet'}),
"exchange": ("""EXCHANGE DEED
Between Thiru. Ganapathy, Ellaiamman Koil Street, Nemili and Thiru. Dharman, Big Street, Nemili, on 1-4-2026. Thiru. Ganapathy gets the B schedule property and Thiru. Dharman the A schedule property.
A SCHEDULE
Ranipet District, Nemili Taluk, 122, Panapakkam Village, S.No.602/1, punja, Hec.0.30.5 = Ac.0.75
B SCHEDULE
Same district and taluk, 123, Melapulam Village, S.No.17/8, punja, Hec.0.28.5 = Ac.0.70
Neither property is mortgaged.
Signatures of both parties
""", {'nature': 'Exchange', 'village': 'Panapakkam', 'sno': '602/1', 'extent': 'Hec.0.30.5'}),
"cancellation of power": ("""DEED OF REVOCATION OF GENERAL POWER OF ATTORNEY
By this deed dated 6 May 2026, I, Dr. Meera Nair, residing at 9, College Lane, Nungambakkam, Chennai 6, revoke the General Power of Attorney given to Mr. Suresh Pillai, residing at 3, Chamiers Road, Nandanam, registered as Document No. 301/2022 in Book 4 at the office of the Sub Registrar, Thousand Lights.
Property covered by the power: vacant land of 3 grounds at Injambakkam Village, Survey No. 156/3, Sholinganallur Taluk.
The agent has been informed by registered post.
Executant
""", {'nature': 'Cancellation', 'pr': '301/2022', 'village': 'Injambakkam', 'sno': '156/3', 'extent': '3 grounds'}),
}

FIELDS = ["nature", "pr", "regno", "village", "street", "street2", "ts", "sno"]
FIELDS += ["extent", "built", "floor", "ref"]


def judge(fields, right):
    """Which fields are right, empty although something could be said, and wrong."""
    result = {"right": [], "empty": [], "wrong": []}
    for name in FIELDS:
        good, got = right.get(name, ""), fields.get(name, "")
        if got.rstrip(".") in [v.rstrip(".") for v in (good if isinstance(good, tuple) else (good,))]:
            result["right"].append(name)
        else:
            result["wrong" if got else "empty"].append(name)
    return result
