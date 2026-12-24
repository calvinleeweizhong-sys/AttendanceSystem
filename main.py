from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters
from telegram_bot_calendar import LSTEP,WMonthTelegramCalendar
from datetime import date, datetime, timedelta
from dateutil.relativedelta import relativedelta
import os
from dotenv import load_dotenv, main
import gspread
import hashlib
import json
import hmac
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, HTTPException, Request
from zoneinfo import ZoneInfo
from pathlib import Path


if os.name == "nt":
    os.startfile("tg://resolve?domain=actualparadestatetestbot")

    # Read .env
# load_dotenv()
    # Load .env file from the same directory as this script, overriding any existing environment variables
load_dotenv(
    dotenv_path=Path(__file__).with_name(".env"),
    override=True
)

# Get the token. Keep in separate file to avoid compromising bot.
TOKEN = os.environ['BOT_TOKEN']

# the 'key' to access the spreadsheet
google_credentials_json = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")

# set timezone to singapore. vercel uses UTC 0. without it time will be 8 hours behind
SG_TZ = ZoneInfo("Asia/Singapore")

if google_credentials_json:
    google = gspread.service_account_from_dict(
        json.loads(google_credentials_json)
    )
else:
    # Keep using your local file when running the bot on your laptop.
    google = gspread.service_account(
        filename="itc2-aps-680918a63076.json"
    )
    
# the link to the spreadsheet
spreadsheet = os.environ['SHEETS_URL']
# spreadsheet = "https://docs.google.com/spreadsheets/d/1hRkWsr8etGJ7d3cJDiZfqWhGTnLlFs5cvP3b4dQIkBE"


# the 'reset' button
SO = "\nMade a mistake? \nPress /start to start over and return to Main Menu."

# open the spreadsheet's sheets
personnel_ws = google.open_by_url(spreadsheet).worksheet('personnel')
wc_ws = google.open_by_url(spreadsheet).worksheet('weekly_commitments')
value_ws = google.open_by_url(spreadsheet).worksheet('values')

# ask question, show
# column = show how many buttons in one row
async def ask(update, question, choices, columns = 1):
    # format those buttons
    buttons = []

    # move two choices at one time
    for i in range(0, len(choices), columns):
        row = [
            InlineKeyboardButton(x, callback_data=x)
            # select those two choices
            for x in choices[i:i + columns]
        ]
        # add them in one row
        buttons.append(row)

    keyboard = InlineKeyboardMarkup(buttons)

    if update.callback_query:
        # A button was clicked: change the existing message.
        await update.callback_query.edit_message_text(
            question,
            reply_markup=keyboard
        )
    else:
        # A command or text was sent: send a new message.
        await update.effective_message.reply_text(
            question,
            reply_markup=keyboard
        )

# Show calendar
async def show_calendar(query, question, context):
    # see if start_date has been instantiated
    try:
        minimum_date = date.fromisoformat(context.user_data['start_date'])
    # if it goes there, then no it has not
    except KeyError:
        minimum_date = date.today()
        
    keyboard, step = WMonthTelegramCalendar(  # noqa: RUF059
        # make it so that end_date cannot be earlier than
        # start_date
        min_date= minimum_date
    ).build()

    await query.edit_message_text(
        question,
        reply_markup=keyboard
    )
                
# Handle ALL button clicks. YOU MUST CONFIGURE THIS IF ANYTHING INVOLVES BUTTON CLICKS.
async def button_pressed(update, context):
    query = update.callback_query
        
    await query.answer()

    stage = context.user_data.get('stage')
    choice = query.data

    # Calendar buttons
    # convert 'cbcal_0_s_d_2026_12_23' to 2026-12-23
    if choice.startswith('cbcal_'):
        # see if start_date has been instantiated
        try:
            minimum_date = date.fromisoformat(context.user_data['start_date'])
        # if it goes there, then no it has not
        except KeyError:
            minimum_date = date.today()
            
        result, keyboard, step = WMonthTelegramCalendar(
            # make it so that end_date cannot be earlier than
            # start_date
            min_date= minimum_date
        ).process(choice)

        if not result:
            await query.edit_message_text(
                f'Choose {LSTEP[step]}:' + SO, # type: ignore
                reply_markup=keyboard
            )
            return

        choice = str(result)

    match stage:
        case 'start':
            if choice == 'v1':
                await v1(update, context)
            if choice == 'v2':
                await v2(update, context)
            return
        case 'v1 select':
            match choice:
                case 'Weekly Commitments':
                    await weekly_commitments(update, context)
                case 'Parade State':
                    await parade_state(update, context)
                case 'Personnel List':
                    await personnel_list(update, context)
        case 'v2 select':
            match choice:
                case 'Parade State 2':
                    await parade_state_2(update, context)
                case 'Personnel List':
                    await personnel_list(update, context)

    if stage in ('who', 'what'):
        await weekly_commitments(update, context, choice)
    else:
        match context.user_data.get('what'):
            case 'Add':
                await wc_a(update, context, choice)

            case 'Edit':
                await wc_e(update, context, choice)

            case 'Delete':
                await wc_d(update, context, choice)

async def start(update,context,choice = None):
    context.user_data.clear()
    context.user_data['stage'] = 'start'

    await ask(update, 'Demo Mode. Pick version to showcase:', [
        'v1',
        'v2'
    ], columns=1)

async def v1(update, context):
    context.user_data.clear()
    context.user_data['stage'] = 'v1 select'

    await ask(update, 'v1 Main Menu:', [
        'Weekly Commitments',
        'Parade State',
        'Personnel List'
    ], columns=1)

async def v2(update, context):
    context.user_data['stage'] = 'v2 select'

    await ask(update, 'v2 Main Menu:', [
        'Parade State 2',
        'Personnel List'
    ])

async def weekly_commitments(update, context, choice = None):
    # Command received: ask their name.
    if choice is None:
        context.user_data.clear()
        context.user_data['stage'] = 'who'

        per_data = personnel_ws.get_all_values()

        per_list = []

        for x in range(1, len(per_data)):
            per_list.append(per_data[x][0])
            
        await ask(update, 'You are?' + SO, per_list, columns=3)
        return  # Stop this call here.

    stage = context.user_data.get('stage')

    match stage:
        case 'who':
            # Name received: save it, 
            context.user_data['who'] = choice

            # move to stage 'what'
            context.user_data['stage'] = 'what'

            # ask what to do
            await ask(
                update,
                'What about your Weekly Commitments?' + SO,
                ['Add', 'Edit', 'Delete'], columns = 1
            )

        case 'what':
            # save the choice
            context.user_data['what'] = choice
            
            # call async def functions depending on choice
            match choice:
                case 'Add':
                    await wc_a(update, context, choice)

                case 'Edit':
                    await wc_e(update, context, choice)

                case 'Delete':
                    await wc_d(update, context, choice)

async def wc_a(update, context, choice):
    query = update.callback_query
    stage = context.user_data.get('stage')
    
    # Decide which question comes next
    match stage:
        case 'what':
            # save choice
            context.user_data['what'] = choice

            # move to next stage
            context.user_data['stage'] = 'weekly'

            # ask question, show options, wait for answer, capture answer
            await ask(update, 'Weekly Commitments?' + SO,
                      ['On Course',
                       'Childcare Leave',
                       'Medical Review',
                       'Medical Appointment',
                       'Medical Leave',
                       'Local Leave',
                       'Overseas Leave',
                       'Stay in Personnel',
                       'Duty',
                       'Others'
                       ], columns = 2)

        case 'weekly':
            # save choice
            context.user_data['weekly'] = choice

            # if weekly = OC, MA, OSL, Duty, Others or OIL, set questions, show questions
            # allow text input, wait for answer, capture answer
            match choice:
                case 'On Course':
                    question = 'Please type in your course name:' + SO

                case 'Medical Appointment':
                    question = f'Please type in where is your {choice} at:' + SO

                case 'Overseas Leave':
                    question = 'Please type in which country you are going to:' + SO

                case 'Duty':
                    question = f'Please type in what {choice} you are doing:' + SO

                case 'Others':
                    question = 'Please type in what it is about:' + SO

                case 'Off in Lieu':
                    question = f'Please enter what your {choice} is from:' + SO

                case _:
                    question = None

            if question:
                # explain what the OIL, Others, OC or MA is for
                context.user_data['stage'] = 'weekly_details'
                await query.edit_message_text(question)

            else:
                await show_calendar(query, 'Choose start date:' + SO, context)
                context.user_data['stage'] = 'start_date'

        case 'start_date':
            context.user_data['start_date'] = choice
            
            await ask(update, 'Start time?' + SO, ['AM', 'PM'])
            
            context.user_data['stage'] = 'start_time'


        case 'start_time':
            context.user_data['start_time'] = choice
            
            await show_calendar(query, 'End date?' + SO, context)

            context.user_data['stage'] = 'end_date'
            
        case 'end_date':
            start_date = context.user_data['start_date']  
            end_date = choice 
            
            context.user_data['end_date'] = choice
            context.user_data['stage'] = 'end_time'

            await ask(update, 'End time?' + SO, ['AM', 'PM'])

        case 'end_time':
            context.user_data['end_time'] = choice

            context.user_data['stage'] = 'done'

            data = context.user_data

            # result = wc_ws.append_row(
            #     [
            #         data['who'],
            #         data['weekly'],
            #         data.get('weekly_details', 'N/A'),
            #         data['start_date'],
            #         data['start_time'],
            #         data['end_date'],
            #         data['end_time'],
            #         'TESTING'
            #     ],
            #     value_input_option='USER_ENTERED',
            #     table_range='A1:H'
            # )

            # print("Saved successfully!")
            # print(result)

            # bot replies to user results
            await query.edit_message_text(
                f"Who: {data['who']}\n"
                f"Weekly: {data['weekly']}\n"
                f"Weekly Details: {data.get('weekly_details', 'N/A')}\n"
                f"Start: {data['start_date']} {data['start_time']}\n"
                f"End: {data['end_date']} {data['end_time']}\n\n"
                "You're done! \n" + SO
            )

            # generate weekly_id from text['who'] + text['weekly'] + text['weekly_details'] +
            # text['start_date'] + text['start_time'] + text['end_date'] + text['end_time']
            # this will be important to be edited or deleted
            data_str = data['who'] + data['weekly'] + data.get('weekly_details', 'N/A') + data['start_date'] + data['start_time'] + data['end_date'] + data['end_time']

            hash_val = hashlib.sha256(data_str.encode()).hexdigest()
            weekly_id = ''.join([c for c in hash_val][:10])

            # append this to spreadsheet
            wc_ws.append_row(
                [
                    data['who'],
                    data['weekly'],
                    data.get('weekly_details', 'N/A'),
                    data['start_date'],
                    data['start_time'],
                    data['end_date'],
                    data['end_time'],
                    weekly_id
                ],
                value_input_option='USER_ENTERED', 
                table_range='A1:H'
            )

        case _:
            await query.edit_message_text(SO)

async def wc_e(update, context, choice):
    query = update.callback_query
    stage = context.user_data.get('stage')
    
    who = context.user_data['who']

    wc_data = wc_ws.get_all_values()

    match stage:
        case 'what':
            buttons = []

            # pull up the recent past and 
            window_start = date.today() - timedelta(days=31)
            window_end = date.today() + timedelta(days=31)

            # cycle through the rows in worksheet weekly_commitments
            # but start from row 1; dont want the headers
            # and end at the last one
            for x in range(1, len(wc_data)):

                # check current row, makes it easier to
                # access the columns
                row = wc_data[x]

                # must convert into date type to compare
                start_date = date.fromisoformat(row[3])
                end_date = date.fromisoformat(row[5])

                if (
                    # pull up their own records, not someone else's
                    row[0] == who 
                    # show WCs whose start_date and end_date end 7 days
                    # within before and after today, including those
                    # dates
                    and start_date <= window_end
                    and end_date >= window_start
                ):
                    # if all three meet, add the record.
                    buttons.append([
                        InlineKeyboardButton(
                            text=f'{row[1]} | {row[3]} ({row[4]}) → {row[5]} ({row[6]}) | ID: {row[7]}',
                            callback_data=f'delete:{row[7]}'
                        )
                    ])

            if not buttons:
                await update.callback_query.edit_message_text(
                    'No recent Weekly Commitments found.' + SO
                )
                return

            await update.callback_query.edit_message_text(
                'Which Weekly Commitment to edit? (NOTE: only those within a month are shown)' + SO,
                reply_markup=InlineKeyboardMarkup(buttons)
            )

            context.user_data['stage'] = 'edit_select'
            return

        case 'edit_select':
            # get the unique_id of the WC. deleting by row is unreliable;
            # empty rows are filled in by bottom rows
            unique_id = choice.split(':')[1]
            context.user_data['unique_id'] = unique_id
            
            context.user_data['edit_select'] = choice

            await ask(update, 'Are you sure?' + SO, ['Yes', 'No'])

            context.user_data['stage'] = 'edit_confirm'

            return

        case 'edit_confirm':
            context.user_data['edit_confirm'] = choice
            
            if context.user_data['edit_confirm'] == 'Yes':
                # edit!
                for row in range(1, len(wc_data)):
                    if wc_data[row][7] == context.user_data['unique_id']:
                        # wc_ws.delete_rows((row+1))

                        context.user_data['stage'] = 'weekly'

                        await ask(update, '(Edited) Weekly Commitments?' + SO,
                                  ['On Course',
                                   'Childcare Leave',
                                   'Medical Review',
                                   'Medical Appointment',
                                   'Medical Leave',
                                   'Local Leave',
                                   'Overseas Leave',
                                   'Stay in Personnel',
                                   'Duty',
                                   'Others'], columns = 2)

                        
        case 'weekly':
            # save choice
            context.user_data['weekly'] = choice

            # if weekly = OC, MA, OSL, Duty, Others or OIL, set questions, show questions
            # allow text input, wait for answer, capture answer
            match choice:
                case 'On Course':
                    question = 'Please type in your course name:' + SO

                case 'Medical Appointment':
                    question = f'Please type in where is your {choice} at:' + SO

                case 'Overseas Leave':
                    question = 'Please type in which country you are going to:' + SO

                case 'Duty':
                    question = f'Please type in what {choice} you are doing:' + SO

                case 'Others':
                    question = 'Please type in what it is about:' + SO

                case 'Off in Lieu':
                    question = f'Please enter what your Off in Lieu is from:' + SO  # noqa: F541

                case _:
                    question = None

            if question:
                # explain what the OIL, Others, OC or MA is for
                context.user_data['stage'] = 'weekly_details'
                await query.edit_message_text(question)

            else:
                await show_calendar(query, 'Choose start date:' + SO, context)
                context.user_data['stage'] = 'start_date'

        case 'start_date':
            context.user_data['start_date'] = choice
            
            await ask(update, 'Start time?' + SO, ['AM', 'PM'])
            
            context.user_data['stage'] = 'start_time'


        case 'start_time':
            context.user_data['start_time'] = choice
            
            await show_calendar(query, 'End date?' + SO, context)

            context.user_data['stage'] = 'end_date'
            
        case 'end_date':
            start_date = context.user_data['start_date']
            end_date = choice
            
            context.user_data['end_date'] = choice
            context.user_data['stage'] = 'end_time'

            await ask(update, 'End time?' + SO, ['AM', 'PM'])

        case 'end_time':
            context.user_data['end_time'] = choice

            context.user_data['stage'] = 'done'

            data = context.user_data

            # bot replies to user results
            await query.edit_message_text(
                f"New Weekly Commitment!\n"
                f"Who: {data['who']}\n"
                f"Weekly: {data['weekly']}\n"
                f"Weekly Details: {data.get('weekly_details', 'N/A')}\n"
                f"Start: {data['start_date']} {data['start_time']}\n"
                f"End: {data['end_date']} {data['end_time']}\n\n"
                "You're done! \n" + SO
            )

            # generate weekly_id from text['who'] + text['weekly'] + text['weekly_details'] +
            # text['start_date'] + text['start_time'] + text['end_date'] + text['end_time']
            # this will be important to be edited or deleted
            new_row_data = [[data['who'], data['weekly'], data.get('weekly_details', 'N/A'), data['start_date'], data['start_time'], data['end_date'], data['end_time']]]

            print(new_row_data)

            # find Weekly Commitment using unique_id
            for row in range(1, len(wc_data)):
                # then, once found
                if wc_data[row][7] == context.user_data['unique_id']:
                    # get the right range by adding 1 to row numbers
                    range_range = 'A' + str(row+1) + ':' + 'G' + str(row+1)

                    # replace the old Weekly Commitment with the new one,
                    # at specified cell ranges, with the new data
                    wc_ws.update(values=new_row_data, range_name = range_range)
            
async def wc_d(update, context, choice):
    stage = context.user_data.get('stage')
    who = context.user_data['who']

    wc_data = wc_ws.get_all_values()

    match stage:
        case 'what':
            buttons = []

            # pull up the recent past and 
            window_start = date.today() - timedelta(days=31)
            window_end = date.today() + timedelta(days=31)

            # cycle through the rows in worksheet weekly_commitments
            # but start from row 1; dont want the headers
            # and end at the last one
            for x in range(1, len(wc_data)):
                # check current row, makes it easier to
                # access the columns
                row = wc_data[x]

                # must convert into date type to compare
                start_date = date.fromisoformat(row[3])
                end_date = date.fromisoformat(row[5])

                if (
                    # pull up their own records, not someone else's
                    row[0] == who 
                    # show WCs whose start_date and end_date end 7 days
                    # within before and after today, including those
                    # dates
                    and start_date <= window_end
                    and end_date >= window_start
                ):
                    # if all three meet, add the record.
                    buttons.append([
                        InlineKeyboardButton(
                            text=f'{row[1]} | {row[3]} ({row[4]}) → {row[5]} ({row[6]}) | ID: {row[7]}',
                            callback_data=f'delete:{row[7]}'
                        )
                    ])

            if not buttons:
                await update.callback_query.edit_message_text(
                    'No recent Weekly Commitments found.' + SO
                )
                return

            await update.callback_query.edit_message_text(
                'Which Weekly Commitment to delete? Which Weekly Commitment to edit? (NOTE: only those within a month are shown)' + SO,
                reply_markup=InlineKeyboardMarkup(buttons)
            )

            context.user_data['stage'] = 'delete_select'
            return

        case 'delete_select':
            # get the unique_id of the WC. deleting by row is unreliable;
            # empty rows are filled in by bottom rows
            unique_id = choice.split(':')[1]
            context.user_data['delete_unique_id'] = unique_id
            
            context.user_data['delete_select'] = choice

            await ask(update, 'Are you sure?' + SO, ['Yes', 'No'])

            context.user_data['stage'] = 'delete_confirm'

            return

        case 'delete_confirm':
            context.user_data['delete_confirm'] = choice
            
            if context.user_data['delete_confirm'] == 'Yes':
                # delete!
                for row in range(1, len(wc_data)):
                    if wc_data[row][7] == context.user_data['delete_unique_id']:
                        wc_ws.delete_rows((row+1))  # noqa: UP034
                        await update.effective_message.reply_text('Record has been deleted.' + SO)
                        pass  # noqa: PIE790
                
            else:
                # dont delete!
                await update.effective_message.reply_text(SO)                
                
async def parade_state_2(update, context):

    stage = context.user_data.get('stage')

    # use match as flowchart
    match stage:
        case 'v2 select':
            # User pressed Parade State 2
            await update.callback_query.edit_message_text(
                'Copy and paste Weekly Commitments from Build-Deep Go-Far here v2'
            )

            # move to next stage
            context.user_data['stage'] = 'after wc'
            return

        case 'after wc':
            def ft(input):
                cy = str(datetime.now().year)

                start_time = None
                end_time = None

                def get_time(text):
                    text = text.upper()

                    if "AM" in text:
                        time = 'AM'
                    elif 'PM' in text:
                        time = 'PM'
                    else:
                        time = None
                        
                    return time
                    

                def remove_time(text):
                    text = text.upper()
                            
                    text = text.replace('(', '')
                    text = text.replace(')', '')
                    
                    if "AM" in text:
                        text = text.replace("AM", "")
                    elif 'PM' in text:
                        text = text.replace("PM", "")
                    else:
                        pass

                    text = text.strip()
                        
                    return text
                

                def add_time(date, time):
                    if time == 'AM':
                        date = date.replace(hour=0,minute=0)
                    elif time == 'PM':
                        date = date.replace(hour=12,minute=0)
                    elif time is None:
                        date = date.replace(hour=0,minute=0)
                        
                    return date

                
                if '-' in input:
                    # multi dates
                    
                    start_date, end_date = input.split('-')

                    start_time = get_time(start_date)
                    end_time = get_time(end_date)

                    start_date = remove_time(start_date)
                    end_date = remove_time(end_date)

                    if len(start_date.split(' ')) == 1:
                        ##print('same month')

                        end_date = end_date  + ' ' + cy

                        end_part = end_date.split(' ')

                        start_date = start_date + ' ' + end_part[1] + ' ' + end_part[2]

                    else:
                        start_date = start_date  + ' ' + cy
                        
                        start_part = start_date.split(' ')
                        end_part = end_date.split(' ')

                        if start_part[1] == 'DEC' and end_part[1] == 'JAN':
                            ##print('next year')
                            end_date = end_date  + ' ' + str(int(cy)+1)
                        else:
                            ##print('next month')
                            end_date = end_date  + ' ' + cy

                    start_date = datetime.strptime(start_date, "%d %b %Y")
                    end_date = datetime.strptime(end_date, "%d %b %Y")

                    start_date = add_time(start_date, start_time)
                    end_date = add_time(end_date, start_time)


                    if start_time == None :
                        start_date.replace(hour=0)

                    if end_time == None:
                        end_date.replace(hour=0)
                        end_date = end_date + relativedelta(days=1)
                        
                else:
                    # single date

                    start_date = input
                            
                    start_time = get_time(start_date)

                    start_date = remove_time(start_date)
                    start_date = start_date + ' ' + cy
                    start_date = datetime.strptime(start_date, "%d %b %Y")
                    start_date = add_time(start_date, start_time)

                    end_date = start_date

                    if start_time == None:
                        start_date.replace(hour=0)
                        end_date.replace(hour=0)
                        end_date = end_date + relativedelta(days=1)


                return start_date, end_date

                # end of ft
            
            # save text pasted by user
            wcl = update.message.text

            # acknowledge receipt
            await update.message.reply_text(
                "Processing..."
            )

            # stage no longer needed anymore
            context.user_data['stage'] = None

            SG_TZ = ZoneInfo("Asia/Singapore")

            today = datetime.now(SG_TZ)
            date = today.date().strftime("%d %b %Y") # "02 Nov 2026"

            # generate the time as of calling /parade_state
            # in the format: HHMM (24h)
            time = today.time().strftime('%H%M') # '1046'

            # get values from worksheets
            per_data = personnel_ws.get_all_values()

            gvl = value_ws.col_values(1)
            gvl.pop(0)

            g1 = gvl[0]
            g2 = gvl[1]
            g3 = gvl[2]

            # totals for each group:
            g1_t = 0
            g2_t = 0
            g3_t = 0

            wc_today = []

            # t = total
            # p = present
            # r = reason

            # get total numbers for each group:
            for x in range(1, len(per_data)):
                row = per_data[x]

                if row[1] == g1:
                    g1_t = g1_t + 1
                elif row[1] == g2:
                    g2_t = g2_t + 1
                if row[1] == g3:
                    g3_t = g3_t + 1

            # total for itc2, present for each group and itc2:
            g1_p = g1_t
            g2_p = g2_t
            g3_p = g3_t
            itc2_t = g1_t + g2_t + g3_t

            g1_r = ''
            g2_r = ''
            g3_r = ''

            # split by line
            wcl = wcl.splitlines()

            # remove first item; not needed
            wcl.pop(0)

            # clean wcl of '', '-' and '- '
            while '' in wcl:
                wcl.remove('')
            while '- ' in wcl:
                wcl.remove('- ')
            while '-' in wcl:
                wcl.remove('-')

            td = datetime.now()

            cy = today.year  # noqa: F841

            # types of weekly commitments
            towc = ['On Course',
                    'Childcare Leave',
                    'Medical Review',
                    'Medical Appointment',
                    'Medical Leave',
                    'Local Leave',
                    'Overseas Leave',
                    'Stay in Personnel',
                    'Duty',
                    'Others']

            for line in wcl:
                if line in towc:
                    type_wc = line

                else:
                    # split into name, weekly commitment and date
                    current_line = line.split(',')

                    for i in range(len(current_line)):
                        current_line[i] = current_line[i].strip()

                    # if current_line[1] is a date, move it to [2] and empty [1]
                    if len(current_line) == 2:
                        current_line.append(current_line[1])
                        current_line[1] = ''

                    t2 = current_line[2].strip()

                    sd, ed = ft(t2)

                    # check if wc happens today
                    if sd <= td <= ed:
                        # if e.g. Type of Weekly Commitment is not in current_line[1], make it so
                        if type_wc not in current_line[1]:
                            if current_line[1] == '':
                                current_line[1] = type_wc
                            else:
                                current_line[1] = type_wc + ' (' + current_line[1] + ')' # type: ignore

                        wc_today.append(current_line)

            # subtract absents from total in each group
            for x in range(0, len(wc_today)):  # noqa: PIE808
                wc_row = wc_today[x]
                name = wc_row[0].strip("-")
                name = wc_row[0].strip("- ")

                for y in range(1, len(per_data)):
                    per_row = per_data[y]
                    if name == per_row[0]:
                        # convert wc from list to str
                        wc_str = wc_row[0] + ', ' + wc_row[1] + ', ' +  wc_row[2]

                        # then in that group, subtract one from group present, 
                        if per_row[1] == g1:
                            g1_p = g1_p - 1
                            g1_r = g1_r + wc_str + '\n' 
                        elif per_row[1] == g2:
                            g2_p = g2_p - 1
                            g2_r = g2_r + wc_str + '\n' 
                        if per_row[1] == g3:
                            g3_p = g3_p - 1
                            g3_r = g3_r + wc_str + '\n' 

            await update.effective_message.reply_text(
                'Company Attendance Report' + '\n' +
                str(date) + '\n\n' +

                str(g1) + '\n' +
                'Present: ' + str(g1_p) + '/' + str(g1_t) + '\n' +
                'Absent: '  + str(g1_t - g1_p) + '/' + str(g1_t) + '\n' +
                str(g1_r) + '\n' +

                str(g2) + '\n' +
                'Present: '  + str(g2_p) + '/' + str(g2_t) + '\n' +
                'Absent: ' + str(g2_t - g2_p) + '/' + str(g2_t) + '\n' +
                str(g2_r) + '\n' +

                str(g3) + '\n' +
                'Present: ' + str(g3_p) + '/' + str(g3_t) + '\n' +
                'Absent: ' + str(g3_t - g3_p) + '/' +  str(g3_t) + '\n' +
                str(g3_r) + '\n' +

                'Total Pax:' + '\n' +
                str(g3_p + g2_p + g1_p) + '/' + str(itc2_t) + '\n' + 
                'Time: ' + str(time) + '\n'
            )

# function to receive and process text from user
async def text_received(update, context):
    # for parade_state_2
    if context.user_data.get('stage') == 'after wc':
        await parade_state_2(update, context)
        return

        # if weekly commitments doesnt have OIL, OC, OIL, Others and MA,
    # and therefore no need for explanation, exit this
    if context.user_data.get('stage') != 'weekly_details':
        return

    ##    answer = update.message.text
    ##
    ##    context.user_data['weekly_details'] = answer

    context.user_data['weekly_details'] = update.message.text

    # move to next stage called 'start_date'
    context.user_data['stage'] = 'start_date'

    # create calendar where obviously the earliest date is today
    keyboard, step = WMonthTelegramCalendar(
        min_date=date.today()
    ).build()

    # show the calendar, and wait for response
    await update.message.reply_text(
        'Choose start date:' + SO,
        reply_markup=keyboard
    )

async def parade_state(update, context):
    # generate today's date in the format: DD Mon YYYY
    today = datetime.now(SG_TZ)
    formatted_date = str(today).split()[0]
    print(formatted_date) # "2026-11-02"
    formatted_date_dby = today.strftime("%d %b %Y") # "02 Nov 2026"

    # generate the time as of calling /parade_state
    # in the format: HHMM (24h)
    time = today.time().strftime('%H%M') # '1046'

    per_data = personnel_ws.get_all_values()

    gvl = value_ws.col_values(1)
    gvl.pop(0)

    g1 = gvl[0]
    g2 = gvl[1]
    g3 = gvl[2]

    # formatted_time = now.strftime('%H%M')
    
    # get values from worksheets
    wc_data = wc_ws.get_all_values()
    per_data = personnel_ws.get_all_values()

    # which Weekly Commitments fall on today:
    wc_today = []

    # totals for each group:
    g1_t = 0
    g2_t = 0
    g3_t = 0

    # t = total
    # p = present
    # r = reason

    # get total numbers for each group:
    for x in range(1, len(per_data)):
        row = per_data[x]

        if row[1] == g1:
            g1_t = g1_t + 1
        elif row[1] == g2:
            g2_t = g2_t + 1
        if row[1] == g3:
            g3_t = g3_t + 1


        # if per_row[1] == g1:
        #     g1_p = g1_p - 1
        #     g1_r = g1_r + wc_str + '\n' 
        # elif per_row[1] == g2:
        #     g2_p = g2_p - 1
        #     g2_r = g2_r + wc_str + '\n' 
        # if per_row[1] == g3:
        #     g3_p = g3_p - 1
        #     g3_r = g3_r + wc_str + '\n' 

    # see which Weekly Commitments fall within today and 'save' it:
    for x in range(1, len(wc_data)):
        row = wc_data[x]
        
        if row[3] <= formatted_date <= row[5]:
            wc_today.append(row)

    # total for itc2, present for each group and itc2:
    g1_p = g1_t
    g2_p = g2_t
    g3_p = g3_t
    itc2_t = g1_t + g2_t + g3_t
    #itc2_p = itc2_t

    g1_r = ''
    g2_r = ''
    g3_r = ''

    # subtract absents from total in each group
    for x in range(0, len(wc_today)):
        #wc_row = wc_today[x]
        for y in range(1, len(per_data)):
            per_row = per_data[y]
            # see which group the person absent is in, subtract one from present
            if wc_today[x][0] == per_row[0]:
                wc_today[x][3] = datetime.strptime(wc_today[x][3], '%Y-%m-%d')
                wc_today[x][3] = wc_today[x][3].strftime('%b %d')

                wc_today[x][5] = datetime.strptime(wc_today[x][5], '%Y-%m-%d')
                wc_today[x][5] = wc_today[x][5].strftime('%b %d')

                if wc_today[x][2] == 'N/A':
                    line = '- ' + wc_today[x][0] + ', ' + wc_today[x][1] + ', ' + wc_today[x][3] + ' - ' + wc_today[x][5]
                else:
                    line = '- ' +  wc_today[x][0] +  ', ' +  wc_today[x][1] +  ' (' +  wc_today[x][2] +  ')' +  ', ' +  wc_today[x][3] +  ' - ' +  wc_today[x][5]
                
                # match per_data[y][1]:
                #     case 'BN HQ':
                #         g1_p = g1_p - 1
                #         g1_r = g1_r + line + '\n'
                #     case 'RSTA':
                #         g2_p = g2_p - 1
                #         g2_r = g2_r + line + '\n'
                #     case 'NSFs + STCs':
                #         g3_p = g3_p - 1
                #         g3_r = g3_r + line + '\n'

                if per_data[y][1] == g1:
                    g1_p = g1_p - 1
                    g1_r = g1_r + line + '\n' 
                elif per_data[y][1] == g2:
                    g2_p = g2_p - 1
                    g2_r = g2_r + line + '\n' 
                if per_data[y][1] == g3:
                    g3_p = g3_p - 1
                    g3_r = g3_r + line + '\n' 


        
    await update.effective_message.reply_text(
        'Company Attendance Report' + '\n' +
        str(formatted_date_dby) + '\n\n' +

        str(g1) + '\n' +
        'Present: ' + str(g1_p) + '/' + str(g1_t) + '\n' +
        'Absent: '  + str(g1_t - g1_p) + '/' + str(g1_t) + '\n' +
        str(g1_r) + '\n' +

        str(g2) + '\n' +
        'Present: '  + str(g2_p) + '/' + str(g2_t) + '\n' +
        'Absent: ' + str(g2_t - g2_p) + '/' + str(g2_t) + '\n' +
        str(g2_r) + '\n' +

        str(g3) + '\n' +
        'Present: ' + str(g3_p) + '/' + str(g3_t) + '\n' +
        'Absent: ' + str(g3_t - g3_p) + '/' +  str(g3_t) + '\n' +
        str(g3_r) + '\n' +

        'Total Pax:' + '\n' +
        str(g3_p + g2_p + g1_p) + '/' + str(itc2_t) + '\n' + 
        'Time: ' + str(time) + '\n'
    )

async def personnel_list(update, context):
    personnel = personnel_ws.get_all_values()

    # print("Running file:", __file__)
    # print("Spreadsheet URL:", spreadsheet)
    # print("Spreadsheet ID:", personnel_ws.spreadsheet_id)
    
    length = 'A' + str(len(personnel)+1) + ':' + 'G' + str(len(personnel)+1)
         
    pl = []
    
    for x in range (0, (len(personnel))):
        rank_name = str(personnel[x][0]) + '|' +  str(personnel[x][1])
        pl.append(rank_name + personnel[x][2])

    await update.effective_message.reply_text(pl)

        
# build the app's code, add the token in, to log in
##bot_app = Application.builder().token(TOKEN).updater(None).build()
bot_app = Application.builder().token(TOKEN).build()

# kick in when /start activates
bot_app.add_handler(CommandHandler('start', start)) 

# kick in when /personnel_list activates
bot_app.add_handler(CommandHandler('personnel_list', personnel_list))

# kick in when /parade_state_2 activates
bot_app.add_handler(CommandHandler('parade_state_2', parade_state_2))

# kick in when buttons pressed
bot_app.add_handler(CallbackQueryHandler(button_pressed)) 

# kick in to enable user typing
# filters.TEXT & ~filters.COMMAND -> handle text, but exclude commands
bot_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_received))

# run the app
# switched from polling to webhooks.
# code runs only when requests come in.
# very tiring and expensive to keep asking every x minutes or so.

#x bot_app.run_polling()
#x os.startfile("tg://resolve?domain=actualparadestatetestbot")

##
WEBHOOK_URL = os.environ["WEBHOOK_URL"].rstrip("/")

# get webhook secret from environment variables
# locally: .env file
# online: Vercel environment variables
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]

# allow the function to have startup and shutdown sections
@asynccontextmanager

# function to start and stop bot when called
async def start_and_stop_bot(app):
   # prepare bot app for use
   await bot_app.initialize()

   # start bot app internally
   await bot_app.start()

   # stop function here when web server runs. once shut down, start from here
   yield

   # stop bot internally
   await bot_app.stop()

   # shut bot down
   await bot_app.shutdown()

# FastAPI() - create FastAPI web app
# lifespan=start_and_stop_bot - tell FastAPI which function
# to use when starting and shutting down
# app - store all of that in variable called 'app'
app = FastAPI(lifespan=start_and_stop_bot)

# if someone sends GET request to "/", execute function home()
@app.get("/")

async def home():
   # return this message to website visitors
   return {"message": "The web server is alive!"}

# if someone sends POST request to "/telegram", execute function telegram_webhook()
@app.post("/telegram")

# request: - variable containing incoming HTTP request
# Request - tell FastAPI that said variable represents said HTTP request
async def telegram_webhook(request: Request):

   # retrieve secret from incoming request
   secret = request.headers.get(
       "X-Telegram-Bot-Api-Secret-Token", ""
   )

   # reject request if secrets do not match
   if not hmac.compare_digest(secret, WEBHOOK_SECRET):
       raise HTTPException(status_code=403)

   # continue processing
   update_data = await request.json()
   update = Update.de_json(update_data, bot_app.bot)
   await bot_app.process_update(update)

   return {"ok": True}
##
##    # start fastAPI server:
##    # open cmd, cd into ITC2_APS folder
##    # python -m uvicorn main:app --reload
##
