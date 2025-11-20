# SchedulerAlgorithmInterface
#   This provides a Strategy design pattern (https://bit.ly/3VvrwFu) interface that enforces
#   consistent interactions between a WFM client (e.g. lambda fn or container) and a
#   SchedulerAlgorithm concrete class.  A client "context" (the lambda fn or contatiner)
#   will interact with a scheduler algorithm only using the methods declared in this
#   interface.
# Note:  the data model for inputs into the Scheduler algorithms are at https://bit.ly/3X290Wl
# Developed circa 2023-01-10
import copy
from abc import ABCMeta, abstractmethod
import importlib
import os
import glob
from typing import Callable, overload
# from pythonlangutil.overload import signature
from datetime import *
import re
import collections
import traceback
from math import gcd

from lib.exceptions import EmptyInputError

DEBUGMODE = False

import logging

# map logging levels
LEVELS = {"NOTSET": logging.NOTSET, "DEBUG": logging.DEBUG, "INFO": logging.INFO,
          "WARNING": logging.WARNING, "ERROR": logging.ERROR, "CRITICAL": logging.CRITICAL}


def lcm(x, y):
    """This function takes two
   integers and returns the L.C.M."""

    # Choose the greater number
    if x > y:
        greater = x
    else:
        greater = y

    while True:
        if (greater % x == 0) and (greater % y == 0):
            lcm = greater
            break
        greater += 1

    return lcm


class NoParsingFilter(logging.Filter):
    def filter(self, record):
        return 'site-packages' not in record.getMessage()


f = NoParsingFilter()
logging.getLogger().addFilter(f)
# handler = logging.FileHandler("scheduler_framework.log","a")
# handler.addFilter( f )
formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
# handler.setFormatter(formatter)
logger = logging.getLogger()
# logger.addHandler(handler)
# logger.setLevel(LEVELS["DEBUG"])      # uncomment to get detailed logging
logger.setLevel(LEVELS["ERROR"])  # uncomment to get reduced logging


def log_message(logLevel, message):
    if "site-packages" in message:
        return
    logger.log(LEVELS[logLevel.upper()], message)


FORECASTDATEFORMAT = '%m/%d/%Y'  # date format parsing
FORECASTDATETIMEFORMAT = '%m/%d/%Y %H:%M:%S'  # date and time parsing
TIMEFORMAT = '%H:%M:%S'  # for time parsing


class ISchedulerAlgorithm2(metaclass=ABCMeta):  # an interface that each algorithm must implement

    # plugins_path = 'plugins/'
    MAXSHIFTSPERDAY = 3  # no more than 3 !

    def __init__(self):
        """all scheduler algorithms have these instance variables"""
        self.min_shifts_per_agent_per_week = 0  # TODO: get from rules
        self.max_shifts_per_agent_per_week = 5  # TODO: get from rules
        self.required_agents_per_shift = None  # TODO: get from Forecast
        self.constraint_vars = None
        self.num_weeks = None
        self.shifts_per_day = None  # will be determined from workplan
        self.shift_names = None
        self.agents = None  # will determine from the workgroup data
        self.num_agents_per_shift = None
        self.shift_intervals = False
        self.shift_intervals_map = {}
        self.agent_tasks_optimal_feasible_status = {}  # per shift
        self.scheduled_agent_shifts = None  # TODO: rewrite to suppport weeks and days
        self.scheduled_agent_tasks = {}  # each shift has own schedule
        self.scheduled_agent_tasks_with_tokens = {}
        self.tasktoken2workplantask = {}
        self.one_day = timedelta(days=1)
        self.rules = None
        self.rules_indexed = None
        self.interval_length = None
        self.min_workplan_task_duration = None
        self.surplus = False

        # different start and end dates:
        self.forecast_start = None
        self.forecast = None
        self.forecast_intervals = None
        self.schedulerequest_start_date = None
        self.schedulerequest_end_date = None
        self.shift_start = None
        self.shift_end = None

        self.shift_details = None
        self.shift_details_indexed = None
        self.workplan_tasks = {}
        self.workplan_tasks_details = {}
        self.agent_schedules_obj_value = None
        self.schedule_days = None
        self.tasks_per_day = {}
        self.shifts_error_messages = {}
        self.worplan_agent_map = None
        self.dow_workplan_map = None
        self.dow_workgroup_map = None

    def get_plugins_path() -> str:
        return 'plugins/'

    @staticmethod
    def scan_plugins() -> str:  # returns JSON with the set of plugins
        prefix = ISchedulerAlgorithm2.get_plugins_path()
        plugins = glob.glob(f"{prefix}/*.py")
        # TODO: format as JSON  (names and descriptions)
        return [plugin.replace(prefix, '', 1).replace('.py', '') for plugin in plugins]

    @staticmethod
    def load_algo_instance(algo_name: str) -> object:
        """given name of a scheduler algorithm plugin, retrieve and return an instance"""
        prefix = ISchedulerAlgorithm2.get_plugins_path()
        prefix_no_slash = prefix.replace('/', '')
        if not algo_name.startswith(prefix):
            algo_name = prefix + algo_name
        m = algo_name.replace('/', '.').replace('.py', '')
        classname = m.replace(prefix_no_slash + '.', '')
        my_module = importlib.import_module(m)
        MyClass = getattr(my_module, classname)
        name = getattr(MyClass, 'name')
        description = getattr(MyClass, 'description')
        instance = MyClass()
        return instance

    # === some PRIVATE methods shared among algorithm plugins to standardize things =====

    def _calculate_t_interval_length(self) -> str:
        """use forecastDetails data to determine the length of a time interval for agent activity"""
        # assume each forecast interval is same
        if not self.interval_length:
            log_message("debug", f"here41c: inside _get_t_interval_length() ...")
            log_message("debug", f"here41d: type(self.forecast) = {type(self.forecast)}, "
                        + f"self.forecast=\n{self.forecast}")
            log_message("debug", f"here41e: self.forecast[0] = {self.forecast[0]}")
            start_time_str = self.forecast[0]['targetStartTime']
            end_time_str = self.forecast[0]['targetEndTime']
            starttime = datetime.strptime(start_time_str, FORECASTDATETIMEFORMAT)
            endtime = datetime.strptime(end_time_str, FORECASTDATETIMEFORMAT)
            interval_length = endtime - starttime
            self.interval_length = interval_length
            log_message("debug", f"here40a: _get_t_interval_length() says interval_length is {self.interval_length}")
        return self.interval_length

    def _get_days_of_week(self) -> list:
        log_message("debug", "getting days of week")
        return ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']

    def _get_dows_from_workplan(self) -> list:
        dows = list(self.shifts_per_day.keys())
        return dows

    def _strip_year_from_str(self, datetimestr: str) -> str:
        new1 = re.sub('\d\d\d\d\-\d\d\-\d\d |\d\d\d\d\/\d\d\/\d\d ', '', datetimestr)
        return new1

    def _strip_date_from_datetime_str(self, datetimestr: str) -> str:
        return datetimestr[-8:]

    def _strip_seconds(self, timestring: str) -> str:
        " strip off the trailing :00 seconds from our time strings"
        regex_sub = re.sub(':\d\d$', '', timestring)
        regex_sub2 = re.sub(' \d\d:\d\d$', '', regex_sub)
        return regex_sub2

    def _strip_minutes_seconds(self, datetimestr: str) -> str:
        regex_sub = re.sub(' \d\d:\d\d:\d\d$', '', datetimestr)
        return regex_sub

    def _add_time(self, a: str, b: str) -> str:
        """ add duration b (string) to clock time a (string) and return the new time as a str"""
        a = self._strip_seconds(a)
        start_h, start_m = [int(val) for val in a.split(':')]
        # start_app = start[1]
        b = self._strip_seconds(b)
        dur_h, dur_m = [int(val) for val in b.split(':')]

        end_m = start_m + dur_m
        end_h = end_m // 60
        end_m %= 60
        end_h += start_h + dur_h

        return f'{end_h:02}:{end_m:02}'

    def _date2dow(self, thedate: str) -> str:
        """ given a date, return the day of the week
            format for thedate is %m/%d/%Y
        """
        thedatetime = datetime.strptime(thedate, FORECASTDATEFORMAT)
        return self._get_days_of_week()[thedatetime.weekday()]

    def _datetime2dow(self, the_date_time: str) -> str:
        """given a datetime value, return the day of the week"""
        return self._get_days_of_week()[the_date_time.weekday()]

    def _date_from_dashed_str(self, datestr: str) -> datetime:
        thedate = datetime.strptime(self._strip_seconds(datestr), '%Y-%m-%d')
        return thedate.date()

    def _week_from_dashed_string(self, datestr: str) -> int:
        date_time = self._date_from_dashed_str(datestr)
        return date_time.isocalendar()[1]

    def _date_from_string(self, datestr: str) -> datetime:
        thedate = datetime.strptime(self._strip_seconds(datestr), '%m/%d/%Y')
        return thedate.date()

    def _time_from_string(self, timestr: str) -> datetime:
        thetime = datetime.strptime(timestr, TIMEFORMAT)
        return thetime.time()

    def _dow_by_index(self, idx: int) -> str:
        dows_of_week = self._get_days_of_week()
        return dows_of_week[idx]

    def _seconds2minutes(self, seconds: int) -> float:
        return int(seconds / 60)

    def _datetime_from_string(self, datetimestr: str) -> datetime:
        return datetime.strptime(datetimestr, FORECASTDATETIMEFORMAT)

    def _datetime2string(self, datetimestr: datetime) -> str:
        return datetimestr.strftime(FORECASTDATETIMEFORMAT)

    def _create_schedule_days(self) -> str:
        """
        Create a set of target schedule days based on intersection of forecast date-times
        and workplan day-times that is used by both scheduling functions.
        Note: forecast date-times is a superset of the workplan day-times.
        e.g. workplan may only be some dow's and time intervals.
        Return a dict data structure like: where 3rd value in each interval list is the
        number of predicated agents required for the interval
{ "SHIFT01": {
        'name': 'SHIFT01',
        'start': '2023-01-23 09:00:00',
        'end': '2023-01-23 18:00:00',
        'dow': 'MON',
        'quantile': 'p80',
        'intervals': [
            ['01/23/2023 09:00:00', '01/23/2023 09:15:00', 2],
            ['01/23/2023 09:15:00', '01/23/2023 09:30:00', 2],
            ['01/23/2023 09:30:00', '01/23/2023 09:45:00', 4],
            ...
            ['01/23/2023 17:45:00', '01/23/2023 18:00:00', 4]
        ],
        'max_predicted_shift_agents': 4
    },
    "SHIFT02": {
        "name": "SHIFT02",
        "dow": "TUE",
        "start": "01/23/2023 18:00:00",
        "end":   "01/24/2023 02:00:00",
        "quantile": "p80"
        "intervals": [
            [ '01/24/2023 18::00', '01/24/2023 18:15:00', 2],
            [ '01/24/2023 18:15:00', '01/24/2023 18:30:00', 0],
            . . .
            [ '01/24/2023 01:45:00', '01/24/2023 02:00', 2]
        ]
        'max_predicted_shift_agents': 2
    },
              ...
}
        """

        def _lookup_shifts_by_interval(datetime_) -> dict:
            """
            Retrieve those shifts that could include the
            given input time interval.
            The current interval could be included in
            shifts from previous day (overnight shifts),
            shifts for current day and shifts that start in
            current day and last to the next day (overnight shifts)
            """
            shifts = collections.OrderedDict()
            datetimes = []
            # previous date, current date, next date
            datetimes.append(datetime_ - self.one_day) if \
                datetime_.date() > self.schedulerequest_start_date.date() else None
            datetimes.append(datetime_)
            datetimes.append(datetime_ + self.one_day) if \
                datetime_.date() < self.schedulerequest_end_date.date() else None
            dates = [datetime.strftime(x, FORECASTDATEFORMAT) for x in datetimes]

            for date_ in dates:
                shifts_on_day = self.shift_details_indexed.get(date_)
                if shifts_on_day:
                    shifts.setdefault(date_, collections.OrderedDict())
                    shifts[date_] = shifts_on_day
            return shifts

        self._align_workplan_forecast_durations()
        self._set_forecast_intervals()
        self._get_workplan_shifts()

        forecast_start = self.forecast_start_date  # a datetime value
        forecast_end = self.forecast_end_date  # a datetime value
        forecast_date_range = forecast_end - forecast_start
        log_message("debug", f"here73b: Forecast is from {forecast_start} to {forecast_end}, "
                    + f"i.e. a range of {forecast_date_range} days.")
        dow_workplan_map = self._get_dow_workplan_map()
        if self.dow_workgroup_map is None:
            self._set_dow_workgroup_map()

        schedule_days = collections.OrderedDict()

        # iterate over forecast intervals, selecting those date-times that correspond
        # to a workplan day-time-range

        for forecast_interval in self.forecast_intervals:
            interval_timestamp = datetime.strptime(forecast_interval['targetStartTime'], FORECASTDATETIMEFORMAT)

            # reject forecast intervals that are outside of the schedulerequest time window
            if interval_timestamp > self.schedulerequest_end_date + self.one_day:
                continue
            if interval_timestamp < self.schedulerequest_start_date:
                continue

            interval_start = datetime.strptime(forecast_interval['targetStartTime'], FORECASTDATETIMEFORMAT)
            interval_end = datetime.strptime(forecast_interval['targetEndTime'], FORECASTDATETIMEFORMAT)
            quantile = forecast_interval['forecast_type']
            agents_reqd = sum(forecast_interval['agents_reqd'])

            # collect shifts and intervals that overlap workplan dow's and shift start/ends
            shifts_by_day = _lookup_shifts_by_interval(interval_start)
            if not shifts_by_day:
                # forecast interval does NOT overlap workplan day
                continue
            # iterate over shifts for previus, current and next days
            for _, shifts_in_a_day in shifts_by_day.items():
                for shift in shifts_in_a_day.values():
                    thedate = datetime.strptime(shift['date'], FORECASTDATEFORMAT)
                    shift_name = shift['shift_name']
                    shift_slot = tuple(shift['shift_time'])
                    workplan_id = shift['workplan_id']
                    dow = shift['dow']
                    if shift_name not in schedule_days:
                        schedule_days[shift_name] = {
                            "name": shift_name,
                            "dow": dow,
                            "quantile": quantile,
                            "intervals": [],
                            # "workplan_id":  dow_workplan_map[dow][shift_slot],
                            "workplan_id": workplan_id,
                            "workgroup_id": self.dow_workgroup_map[dow][shift_slot],
                            "tasks": self.tasks_per_day[dow][shift_slot[0], shift_slot[1], workplan_id]
                        }
                        shift['max_predicted_shift_agents'] = 0
                        shift['last_agents_reqd'] = 0
                        self.shifts_error_messages[shift_name] = {}

                    time_start = self._time_from_string(shift_slot[0])
                    time_end = self._time_from_string(shift_slot[1])
                    shift_start_time = datetime.combine(thedate, time_start)
                    is_night_shift = time_end < time_start
                    # if it is overnight shifts, the end date of the shift
                    # will be on the next day
                    if is_night_shift:
                        shift_end_time = datetime.combine(thedate + timedelta(days=1), time_end)
                    else:
                        shift_end_time = datetime.combine(thedate, time_end)
                    shift_duration = shift_end_time - shift_start_time
                    if interval_end > shift_end_time:
                        # skip forecast interval because interval_start - interval_end is BEFORE shift start shift_start_time
                        continue
                    if interval_start < shift_start_time:
                        # skip forecast interval because interval_start - interval_end is AFTER shift end shift_end_time
                        continue
                    if shift_end_time > self.forecast_end_date:
                        # skip shifts that doesn't have full forecast data
                        continue

                    schedule_days[shift_name]['intervals'].append([
                        datetime.strftime(interval_start, FORECASTDATETIMEFORMAT),
                        datetime.strftime(interval_end, FORECASTDATETIMEFORMAT),
                        agents_reqd
                    ])
                    max_predicted_shift_agents = max(agents_reqd, shift['last_agents_reqd'])
                    shift['last_agents_reqd'] = max_predicted_shift_agents
                    schedule_days[shift_name]['max_predicted_shift_agents'] = max_predicted_shift_agents
                    schedule_days[shift_name]['shift_duration'] = str(shift_duration)
                    schedule_days[shift_name]['start'] = str(shift_start_time)
                    schedule_days[shift_name]['end'] = str(shift_end_time)

        log_message("debug", f"here73j2: schedule_days = {schedule_days}")

        # trim shifts that do not have forecast data
        schedule_days_new = copy.deepcopy(schedule_days)
        for shift_name in schedule_days.keys():
            if not schedule_days[shift_name]['intervals']:
                del schedule_days_new[shift_name]

        self.schedule_days = schedule_days_new

        # calc and store number of schedule days
        log_message("debug", f"here73j3: keys of schedule_days = {schedule_days_new.keys()}")
        self.num_schedule_days = len(schedule_days_new)

        # save the shift names
        self.shift_names = list(schedule_days_new.keys())
        log_message("debug", f"here73j4: shift names = {self.shift_names}")

        self._validate_workplan_tasks(schedule_days_new)

    def _create_schedule_days_old(self) -> str:
        """
        Create a set of target schedule days based on intersection of forecast date-times
        and workplan day-times that is used by both scheduling functions.
        Note: forecast date-times is a superset of the workplan day-times.
        e.g. workplan may only be some dow's and time intervals.
        Return a dict data structure like: where 3rd value in each interval list is the
        number of predicated agents required for the interval
{ "SHIFT01": {
        'name': 'SHIFT01',
        'start': '2023-01-23 09:00:00',
        'end': '2023-01-23 18:00:00',
        'dow': 'MON',
        'quantile': 'p80',
        'intervals': [
            ['01/23/2023 09:00:00', '01/23/2023 09:15:00', 2],
            ['01/23/2023 09:15:00', '01/23/2023 09:30:00', 2],
            ['01/23/2023 09:30:00', '01/23/2023 09:45:00', 4],
            ...
            ['01/23/2023 17:45:00', '01/23/2023 18:00:00', 4]
        ],
        'max_predicted_shift_agents': 4
    },
    "SHIFT02": {
        "name": "SHIFT02",
        "dow": "TUE",
        "start": "01/23/2023 18:00:00",
        "end":   "01/24/2023 02:00:00",
        "quantile": "p80"
        "intervals": [
            [ '01/24/2023 18::00', '01/24/2023 18:15:00', 2],
            [ '01/24/2023 18:15:00', '01/24/2023 18:30:00', 0],
            . . .
            [ '01/24/2023 01:45:00', '01/24/2023 02:00', 2]
        ]
        'max_predicted_shift_agents': 2
    },
              ...
}
        """
        shift_names = []

        forecast_start = self.forecast_start_date  # a datetime value
        forecast_end = self.forecast_end_date  # a datetime value
        forecast_date_range = forecast_end - forecast_start
        log_message("debug", f"here73b: Forecast is from {forecast_start} to {forecast_end}, "
                    + f"i.e. a range of {forecast_date_range} days.")
        workplan_shifts_lookup = self._determine_num_shifts_per_day()
        dow_workplan_map = self._get_dow_workplan_map()
        if self.dow_workgroup_map is None:
            self._set_dow_workgroup_map()
        log_message("debug", f"here73b2: workplan_shifts_lookup={workplan_shifts_lookup}")

        schedule_days = collections.OrderedDict()
        shift_num = 0

        # iterate over forecast intervals, selecting those date-times that correspond
        # to a workplan day-time-range
        last_dow = None
        for forecast_interval in self.forecast_intervals:

            # FIXME: simplify this redundancy
            interval_timestamp = datetime.strptime(forecast_interval['targetStartTime'], FORECASTDATETIMEFORMAT)
            thedate = self._date_from_string(forecast_interval['targetStartTime'])

            # reject forecast intervals that are outside of the schedulerequest time window
            if interval_timestamp > self.schedulerequest_end_date + self.one_day:
                log_message("debug", f"here73c2: interval_timestemp beyond schedulerequest_end_date")
                continue
            if interval_timestamp < self.schedulerequest_start_date:
                log_message("debug", f"here73c3: interval_timestemp before schedulerequest_start_date")
                continue
            log_message("debug", f"here73d: forecast_interval is WITHIN schedulerequest")
            interval_start = datetime.strptime(forecast_interval['targetStartTime'], FORECASTDATETIMEFORMAT)
            interval_end = datetime.strptime(forecast_interval['targetEndTime'], FORECASTDATETIMEFORMAT)
            dow = self._datetime2dow(interval_timestamp)
            quantile = forecast_interval['forecast_type']
            log_message("debug", f"here73a1: forecast_interval={forecast_interval}")
            agents_reqd = sum(forecast_interval['agents_reqd'])
            log_message("debug", f"here73a2: interval_timestamp={interval_timestamp}, interval_start={interval_start}, "
                        + f"interval_end={interval_end}, dow={dow}, "
                        + f"agents_reqd = {agents_reqd}")

            # collect shifts and intervals that overlap workplan dow's and shift start/ends
            shift_times = workplan_shifts_lookup.get(dow, None)
            if not shift_times:
                log_message("debug", f"here73g: forecast interval does NOT overlap workplan day {dow}")
                continue
            log_message("debug", f"here73h: forecast interval and workplan DO OVERLAP on DOW")
            if dow != last_dow:

                shifts = list()
                last_dow = dow
                for ind, shift_slot in enumerate(shift_times):
                    shift_slot = tuple(shift_slot)
                    shift = dict()
                    shift_num += 1
                    shift['shift_name'] = 'SHIFT' + str(shift_num).zfill(2)
                    schedule_days[shift['shift_name']] = {
                        "name": shift['shift_name'],
                        "dow": dow,
                        "quantile": quantile,
                        "intervals": [],
                        "workplan_id": dow_workplan_map[dow][shift_slot],
                        "workgroup_id": self.dow_workgroup_map[dow][shift_slot],
                        "tasks": self.tasks_per_day[dow][shift_slot]
                    }
                    shift['max_predicted_shift_agents'] = 0
                    shift['last_agents_reqd'] = 0
                    shifts.append(shift)
                    self.shifts_error_messages[shift['shift_name']] = []
                    log_message("debug", f"here73h2: processing shift {shift['shift_name']}...")
            for ind in range(len(shift_times)):

                shift_end_time = datetime.combine(thedate, self._time_from_string(shift_times[ind][1]))
                shift_start_time = datetime.combine(thedate, self._time_from_string(shift_times[ind][0]))

                # Store the original shift start and end time to restore them
                # if needed after handling the night shift.
                original_shift_end_time = shift_end_time
                original_shift_start_time = shift_start_time
                is_night_shift = shift_end_time < shift_start_time

                # If end in the morning and starts at the evening, then shift end in the next day
                if is_night_shift:
                    shift_duration = (shift_end_time + timedelta(days=1) - shift_start_time)
                    shift_duration_hour = shift_duration.seconds // 3600
                    shift_duration_minute = (shift_duration.seconds // 60) % 60
                    shift_start_time = shift_start_time - timedelta(hours=shift_end_time.hour,
                                                                    minutes=shift_end_time.minute)
                    shift_end_time = shift_start_time + timedelta(hours=shift_duration_hour,
                                                                  minutes=shift_duration_minute)
                else:
                    shift_duration = shift_end_time - shift_start_time
                if interval_end > shift_end_time:  # skip forecast interval
                    log_message("debug",
                                f"here73e1: interval ({interval_start} - {interval_end}) is BEFORE shift start {shift_start_time}")
                    continue
                if interval_start < shift_start_time:  # skip forecast interval
                    log_message("debug",
                                f"here73e2: interval ({interval_start} - {interval_end}) is AFTER shift end {shift_end_time}")
                    continue
                log_message("debug",
                            f"here73f: for {shifts[ind]['shift_name']} forecast interval ({interval_start} - {interval_end}) OVERLAPS with workplan ({shift_start_time} - {shift_end_time})!"
                            )
                # Set start and end to the original shift start and end time
                # (in case that they were modified when handling the night shift)
                schedule_days[shifts[ind]['shift_name']]['start'] = f"{original_shift_start_time}"
                schedule_days[shifts[ind]['shift_name']]['end'] = f"{original_shift_end_time}"
                # Adjust the interval times
                # (in case that they were modified when handling the night shift)
                if is_night_shift:
                    adjusted_interval_start = interval_start + timedelta(hours=original_shift_end_time.hour,
                                                                         minutes=original_shift_end_time.minute)
                    adjusted_interval_end = interval_end + timedelta(hours=original_shift_end_time.hour,
                                                                     minutes=original_shift_end_time.minute)
                else:
                    adjusted_interval_start = interval_start
                    adjusted_interval_end = interval_end
                schedule_days[shifts[ind]['shift_name']]['intervals'].append([
                    datetime.strftime(adjusted_interval_start, FORECASTDATETIMEFORMAT),
                    datetime.strftime(adjusted_interval_end, FORECASTDATETIMEFORMAT),
                    agents_reqd
                ])
                max_predicted_shift_agents = max(agents_reqd, shifts[ind]['last_agents_reqd'])
                shifts[ind]['last_agents_reqd'] = max_predicted_shift_agents
                schedule_days[shifts[ind]['shift_name']]['max_predicted_shift_agents'] = max_predicted_shift_agents
                schedule_days[shifts[ind]['shift_name']]['shift_duration'] = str(shift_duration)

                log_message("debug", f"here73f1: shift {shifts[ind]['shift_name']} processed.")

        # trim the last non-overlapping interval
        if not schedule_days[shifts[ind]['shift_name']]['intervals']:
            del schedule_days[shifts[ind]['shift_name']]

        # del schedule_days['SHIFT39'], schedule_days['SHIFT40']		# TODO: some shifts has incorrect number of intervals
        # log_message( "debug", f"here73j1: schedule_days[SHIFT01] = {schedule_days['SHIFT01']}")
        log_message("debug", f"here73j2: schedule_days = {schedule_days}")

        self.schedule_days = schedule_days

        # calc and store number of schedule days
        log_message("debug", f"here73j3: keys of schedule_days = {schedule_days.keys()}")
        self.num_schedule_days = len(schedule_days)

        # save the shift names
        self.shift_names = list(schedule_days.keys())
        log_message("debug", f"here73j4: shift names = {self.shift_names}")

        self._validate_workplan_tasks(schedule_days)

    def _get_symbol_working(self) -> str:
        return 'W'

    def _get_symbol_off_work(self) -> str:
        return 'O'

    # activity symbols:

    def _get_symbol_onqueue(self) -> str:
        return 'Q'

    def _get_symbol_break(self) -> str:
        return 'b'

    def _get_symbol_meal(self) -> str:  # long break
        return 'M'

    def _get_symbol_training(self) -> str:
        return 'T'

    def _get_symbol_meeting(self) -> str:
        return 'mt'

    def _map_category2token(self, category: str) -> str:
        """
        given a taskCategory value from the workplan data, convert to the appropriate
        single-letter token for the task category.
        """
        if category == 'onqueue':
            return self._get_symbol_onqueue()
        elif category == 'break':
            return self._get_symbol_break()
        elif category == 'meal':
            return self._get_symbol_meal()
        elif category == 'training':
            return self._get_symbol_training()
        elif category == 'meeting':
            return self._get_symbol_meeting()

    def _mapttoken2taskid(self, t: str) -> str:
        """
        given a task token (e.g. 'Q'), convert it back into the corresponding taskId
        """
        taskid = str(self.tasktoken2workplantask[t])
        return taskid

    def _interval2minutes(self, interval_length):
        return interval_length * self.get_interval_length()

    def _create_intervals_from_range(self, start_time: str, end_time: str, time_delta: int) -> list:
        """
        Creates list with interval slots with given time_delta.
        """
        the_date = datetime.now().date()
        start_time = self._time_from_string(start_time)
        end_time = self._time_from_string(end_time)
        start_time = datetime.combine(the_date, start_time)
        end_time = datetime.combine(the_date, end_time)
        # Handling the night shift case
        if end_time < start_time:
            end_time = end_time + timedelta(days=1)
        time_intervals = []
        start_time_slot = start_time

        while start_time_slot < end_time:
            end_time_slot = start_time_slot + timedelta(minutes=time_delta)
            time_intervals.append([start_time_slot.time(), end_time_slot.time()])
            start_time_slot = end_time_slot
        return time_intervals

    def _create_valid_intervals_for_task(self, shift_intervals: list, task_start_time: str, task_end_time: str,
                                         task_length: int) -> list:
        """
        Get indexes of intervals (start and end) where each task can be performed.
        """
        # Dummy date to handle overnight shift. It helps to understand
        # whether shift interval or task interval belongs to current day or next day if it is overnight
        the_dummy_date = date(year=2024, month=1, day=3)

        def _add_timedelta(time: datetime.time, **timedelta_kwargs) -> datetime.time:
            """
            Helper function to add timedelta to the datetime.time as it is
            not supported by default.
            """
            time = datetime.combine(the_dummy_date, time)
            time += timedelta(**timedelta_kwargs)
            return time

        task_start_time = self._time_from_string(task_start_time)
        task_end_time = self._time_from_string(task_end_time)

        start_shift_time = shift_intervals[0][0]
        end_shift_time = shift_intervals[-1][0]
        adjusted_shift_intervals = [[_add_timedelta(_time[0]), _add_timedelta(_time[1])] for _time in shift_intervals]

        # Check if need to handle the night shift for the logic to work properly
        # Here we add +1 day (24 hours) to intervals that start next day after midnight
        if end_shift_time < start_shift_time:
            _hours_to_add = 24  # equals to 1 day
            midnight = time(hour=0, minute=0, second=0)
            midnight_index = [interval[0] for interval in shift_intervals].index(midnight)
            current_day_intervals = [_time for n, _time in enumerate(shift_intervals) if n < midnight_index]
            next_day_intervals = [_time for n, _time in enumerate(shift_intervals) if n >= midnight_index]
            current_day_intervals = [[_add_timedelta(_time[0]), _add_timedelta(_time[1])]
                                     for _time in current_day_intervals]
            next_day_intervals = [
                [_add_timedelta(_time[0], hours=_hours_to_add), _add_timedelta(_time[1], hours=_hours_to_add)]
                for _time in next_day_intervals]
            adjusted_shift_intervals = [*current_day_intervals, *next_day_intervals]

        # Choose appropriate date for task
        shift_intervals_start = [interval[0] for interval in shift_intervals]
        shift_intervals_end = [interval[1] for interval in shift_intervals]
        task_start_time_idx = shift_intervals_start.index(task_start_time)
        task_end_time_idx = shift_intervals_end.index(task_end_time)
        task_start_time = datetime.combine(adjusted_shift_intervals[task_start_time_idx][0].date(), task_start_time)
        task_end_time = datetime.combine(adjusted_shift_intervals[task_end_time_idx][1].date(), task_end_time)

        # Iterate over shifts intervals and define whether task intervals belongs to shift intervals
        intervals_for_task = []
        start_time_found = False
        start_time_idx = 0
        end_time_idx = len(shift_intervals)

        for int_num, interval in enumerate(adjusted_shift_intervals):

            if interval[0] >= task_start_time and interval[1] <= task_end_time and not start_time_found:
                start_time_found = True
                start_time_idx = int_num

            if interval[1] >= task_end_time:
                end_time_idx = int_num
                if start_time_found:
                    intervals_for_task.extend([start_time_idx, end_time_idx, task_length])
                start_time_found = False

        return intervals_for_task

    def _determine_num_shifts_per_day(self) -> None:
        """
        convert workplan shifts into lookup structure like:
        { 'MON': [ [starttime, endtime], [starttime2, endtime2],  ...],
          'TUE': [ [startime1, endtime1], [startime2, enddtime2], ...]
            ...
        }
        and also collect workplan task details
        """
        shifts_on_dow = {}
        set_of_dows = {}
        shifts_per_day = {}
        tasks_on_dow = {}

        for shift in self.workplan:
            # log_message( "debug", f"here57b: shift={shift}" )
            dow = shift['shiftDay']
            shift_start = shift['absoluteStartTime']
            shift_end = shift['absoluteEndTime']
            workplan_id = shift['workplanId']
            dow_shift = dow + str(workplan_id) + shift_start + shift_end

            # we also collect here the taskId windowStart/EndTime, taskName, and taskCategory
            # create a bi-directional map between task defn and task token
            task_id = shift['taskId']

            shift_day_id = shift['shiftDayId']
            shift_profile_id = shift["shiftProfileId"]
            shift_days2tasks_id = shift["shiftdays2tasksId"]
            # task_token = 'T' + str(task_id)
            task_category = shift['taskCategory']
            task_token = self._map_category2token(task_category)
            task_name = shift['taskName']
            task_length = int(int(shift['taskLength']) / 60)
            earliest_time = shift['windowStartTime']
            latest_time = shift['windowEndTime']
            self.workplan_tasks[task_id] = {
                'task_id': task_id,
                'task_token': task_token,
                'task_name': task_name,
                'task_category': task_category,
                'earliest_time': earliest_time,
                'latest_time': latest_time,
                'task_length': task_length
            }
            key = f"{workplan_id}/{dow}/{shift_start}/{shift_end}"
            if key not in self.workplan_tasks_details:
                self.workplan_tasks_details[key] = {}
            if task_id not in self.workplan_tasks_details[key]:
                self.workplan_tasks_details[key][task_id] = {
                    "task_token": task_token,
                    "workplan_id": workplan_id,
                    "shift_day_id": shift_day_id,
                    "shift_profile_id": shift_profile_id,
                    "shift_days2tasks_id": shift_days2tasks_id
                }
            self.workplan_tasks_details[key][task_id].setdefault('time_slots', [])
            self.workplan_tasks_details[key][task_id]['time_slots'].append(
                {'earliest_time': earliest_time,
                 'latest_time': latest_time}
            )
            self.tasktoken2workplantask[task_token] = task_id

            # collect & name dow shifts for each day of the week
            if dow not in set_of_dows:
                set_of_dows[dow] = 1
                shifts_on_dow[dow] = []
                tasks_on_dow[dow] = {}
            if dow_shift not in shifts_per_day:
                shifts_per_day[dow_shift] = 1
                shifts_on_dow[dow].append([shift_start, shift_end, workplan_id])
                if (shift_start, shift_end, workplan_id) not in tasks_on_dow[dow]:
                    tasks_on_dow[dow][(shift_start, shift_end, workplan_id)] = {}

            task_start_time = shift['windowStartTime']
            task_end_time = shift['windowEndTime']
            interval_length = self.get_interval_length()
            shift_intervals = self._create_intervals_from_range(shift_start, shift_end, interval_length)
            task_length_intervals = int(task_length / interval_length)
            task_valid_intervals = self._create_valid_intervals_for_task(shift_intervals, task_start_time,
                                                                         task_end_time, task_length_intervals)
            if task_category not in tasks_on_dow[dow][(shift_start, shift_end, workplan_id)] and task_valid_intervals:
                tasks_on_dow[dow][(shift_start, shift_end, workplan_id)][task_category] = []
            if task_valid_intervals:
                tasks_on_dow[dow][(shift_start, shift_end, workplan_id)][task_category].append({
                    'start_task_interval': task_valid_intervals[0],
                    'end_task_interval': task_valid_intervals[1],
                    'task_duration': task_valid_intervals[2],
                    'workplan_id': workplan_id
                })

        log_message("debug", f"here31: shifts_on_dow=\n{shifts_on_dow}")
        log_message("debug", f"here31b: self.tasktoken2workplantask = {self.tasktoken2workplantask}")
        self.shifts_per_day = shifts_on_dow
        self.tasks_per_day = tasks_on_dow
        return self.shifts_per_day

    def _get_workplan_shifts(self) -> None:
        """convert workplan shifts into lookup structure like:
        { 'MON1': { 'dow': 'MON', date': '2/17/2023', 'shift_time': ['09:00:00, '18:00:00'], 'shift_name': 'SHIFT01', 'tasks': ... },
          'TUE1': { 'dow': 'TUE','date': '2/18/2023', 'shift_time': ['09:00:00, '18:00:00'], 'shift_name': 'SHIFT02', 'tasks': ... },
            ...
          'MON2': { 'dow': 'MON','date': date, 'shift_time': ['09:00, '18:00'], , 'shift_name': 'SHIFT03', 'tasks': ... },
           ...
         }
        """
        self._determine_num_shifts_per_day()  # sets self.shifts_per_day inst. var.
        dows_from_workplan = self._get_dows_from_workplan()
        self._set_dow_workplan_map()
        num_days_in_week = len(self._get_days_of_week())
        d = 0
        shift_num = 1
        seen_dow = {}
        shift_details = {}
        shift_details_indexed = collections.OrderedDict()

        # iterate over the days of the schedule request, setting start/end times
        schedule_date = self.schedule_start_date
        end_date = self.schedule_end_date
        while schedule_date <= end_date:
            dow_num = d % num_days_in_week
            dow = self._dow_by_index(dow_num)
            dow = (schedule_date.strftime('%a')).upper()
            if dow in dows_from_workplan:
                shift_date = schedule_date.strftime(FORECASTDATEFORMAT)
                for shift in self.shifts_per_day[dow]:
                    shift_start = shift[0]
                    shift_end = shift[1]
                    workplan_id = shift[2]
                    if not dow in seen_dow:
                        seen_dow[dow] = 1
                    else:
                        seen_dow[dow] += 1
                    shift_name = dow + str(seen_dow[dow])
                    shift_details[shift_name] = {
                        'dow': dow,
                        'date': shift_date,
                        'shift_name': 'SHIFT' + str(shift_num).zfill(2),
                        'shift_time': [shift_start, shift_end],
                        'workplan_id': workplan_id,
                        'tasks': self.tasks_per_day[dow][(shift_start, shift_end, workplan_id)]
                    }
                    shift_details_indexed.setdefault(shift_date, collections.OrderedDict())
                    key = f'{shift_start}/{shift_end}/{workplan_id}'
                    shift_details_indexed[shift_date][key] = {
                        'dow': dow,
                        'date': shift_date,
                        'shift_name': 'SHIFT' + str(shift_num).zfill(2),
                        'workplan_id': workplan_id,
                        'shift_time': [shift_start, shift_end],
                        'tasks': self.tasks_per_day[dow][(shift_start, shift_end, workplan_id)]
                    }
                    shift_num += 1

            d += 1
            schedule_date += self.one_day
        self.shift_details = shift_details
        self.shift_details_indexed = shift_details_indexed

    def _set_dow_workgroup_map(self):
        dow_workgroup_map = {}
        for dow, shifts in self.dow_workplan_map.items():
            dow_workgroup_map.setdefault(dow, {})
            for shift_time_slot, workplan_ids in shifts.items():
                dow_workgroup_map[dow].setdefault(shift_time_slot, [])
                workgroup_ids = [agent['worgroup_id'] for agent in self.agents.values() for workplan_id in workplan_ids
                                 if agent['workplan_id'] == workplan_id]
                dow_workgroup_map[dow][shift_time_slot].extend(set(workgroup_ids))
        self.dow_workgroup_map = dow_workgroup_map

    def _get_num_schedule_days(self) -> int:
        """calculates the number of days to be scheduled"""
        return (self.num_schedule_days)

    def _determine_num_weeks(self) -> None:
        """examine first forecast record's start date / end date to determine num weeks"""
        start_timestamp = datetime.strptime(self.forecast[0]['startDate'], FORECASTDATEFORMAT)
        end_timestamp = datetime.strptime(self.forecast[0]['endDate'], FORECASTDATEFORMAT)
        delta = end_timestamp - start_timestamp
        num_weeks = round(delta.days / 7.0)
        self.num_weeks = num_weeks

    def _set_schedule_start_end_dates(self, startdate: str, enddate: str) -> None:
        """
            dates are strings of format %m/%d/%Y.
        """
        startdate2 = self._strip_seconds(startdate)
        enddate2 = self._strip_seconds(enddate)
        log_message("debug", f"here33a: startdate2={startdate2}, enddate2={enddate2}")
        sdateobj = datetime.strptime(startdate2, FORECASTDATEFORMAT)  # '%m/%d/%Y')
        dow_num = sdateobj.weekday()
        log_message("debug", f"here33b: input startdate={startdate2}, dow_num={dow_num}")
        self.schedule_start_date = sdateobj
        self.schedule_end_date = datetime.strptime(enddate2, FORECASTDATEFORMAT)
        log_message("info", "schedule start and end dates fed to algorithm")

    def _set_forecast_intervals(self):

        forecast_intervals = {}
        for val in self.forecast:
            targetStartTime = val['targetStartTime']
            if targetStartTime not in forecast_intervals:
                forecast_intervals[targetStartTime] = {}

                forecast_intervals[targetStartTime]['targetStartTime'] = targetStartTime
                forecast_intervals[targetStartTime]['targetEndTime'] = val['targetEndTime']
                forecast_intervals[targetStartTime]['forecast_type'] = val['forecast_type']
                forecast_intervals[targetStartTime]['agents_reqd'] = []
            forecast_intervals[targetStartTime]['agents_reqd'].append(val['agents_reqd'])
        self.forecast_intervals = list(forecast_intervals.values())

    def _get_forecast_intervals(self):
        return self.forecast_intervals

    def _validate_workplan_tasks(self, schedule_days):
        schedule_days_copy = copy.deepcopy(schedule_days)
        staff_required = self._is_staff_required()

        for shift_name, shift_details in schedule_days_copy.items():
            below_threshold_agents = shift_details["max_predicted_shift_agents"] <= 2

            all_intervals = self._collect_intervals(shift_name, shift_details, below_threshold_agents, staff_required)

            self._validate_overlapping_intervals(all_intervals, shift_name, below_threshold_agents, staff_required)

    def _is_staff_required(self) -> bool:
        try:
            return self.rules[0]["ruleName"] == "staff required" and int(self.rules[0]["ruleValue"]) > 0
        except Exception:
            return False

    def _collect_intervals(self, shift_name, shift_details, below_threshold_agents, staff_required):
        all_intervals = []

        for task_name, task_intervals in shift_details['tasks'].items():
            if task_name == "onqueue":
                continue

            for interval in task_intervals:
                task_duration = interval['end_task_interval'] - interval['start_task_interval'] + 1
                min_task_duration = interval['task_duration']

                # since we changed the logic for staff_required, commentig out it for now
                # if below_threshold_agents and staff_required:
                # 	min_task_duration *= 2

                if task_duration < min_task_duration:
                    message = (f"The {task_name} task interval is too small. "
                               f"The minimal duration is {self._interval2minutes(min_task_duration)} minutes, "
                               f"but got {self._interval2minutes(task_duration)} minutes.")

                    error_key = "task_duration_error"

                    self.set_shift_error_messages(shift_name, error_key, message)

                all_intervals.append((task_name, interval))

        return all_intervals

    def _validate_overlapping_intervals(self, intervals, shift_name, below_threshold_agents, staff_required):
        overlapping_tasks = {}

        for task_name, interval in intervals:
            task_duration = interval['end_task_interval'] - interval['start_task_interval'] + 1
            interval['new_task_duration'] = task_duration

        # since we changed the logic for staff_required, commentig out it for now
        # if below_threshold_agents and staff_required:
        # 	interval['task_duration'] *= 2

        for i in range(len(intervals)):
            current_task_name, current_interval = intervals[i]
            unique_current_task_name = f"{current_task_name}_{i}"
            for j in range(len(intervals)):
                if i != j:
                    other_task_name, other_interval = intervals[j]
                    if other_interval['start_task_interval'] <= current_interval['end_task_interval'] \
                            and other_interval['end_task_interval'] >= current_interval['start_task_interval']:
                        if unique_current_task_name not in overlapping_tasks:
                            overlapping_tasks[unique_current_task_name] = []
                        current_interval['new_task_duration'] -= other_interval['task_duration']
                        overlapping_tasks[unique_current_task_name].append(other_task_name)

        for i, (task_name, interval) in enumerate(intervals):
            if interval['new_task_duration'] < interval['task_duration']:
                unique_task_name = f"{task_name}_{i}"

                overlapping_task_names = ", ".join(overlapping_tasks[unique_task_name])
                message = f"Overlapping error, task - {task_name} overlaps " \
                          f"with {overlapping_task_names}. The time window is too narrow to fit all overlapping tasks. " \
                          f"Fix overlaps or extend intervals or add shift agents to get the optimal work plan."

                error_key = "task_overlap_error"

                self.set_shift_error_messages(shift_name, error_key, message)

    def _set_dow_workplan_map(self):
        dow_workplan_map = dict.fromkeys(self._get_dows_from_workplan(), {})
        for dow_workplan in self.workplan:
            dow = dow_workplan['shiftDay']
            workplan_start_time = dow_workplan['absoluteStartTime']
            workplan_end_time = dow_workplan['absoluteEndTime']
            shift_time = (workplan_start_time, workplan_end_time)
            workplan_id = dow_workplan['workplanId']
            if shift_time not in dow_workplan_map[dow]:
                dow_workplan_map[dow][shift_time] = []
            if workplan_id not in dow_workplan_map[dow][shift_time]:
                dow_workplan_map[dow][shift_time].append(workplan_id)
        self.dow_workplan_map = dow_workplan_map

    def _get_dow_workplan_map(self):
        return self.dow_workplan_map

    def _get_worplan_agent_map(self):
        return self.worplan_agent_map

    def _split_forecast_intervals(self, min_workplan_task_duration):
        new_forecast = []
        for item in self.forecast:
            target_start_time = self._datetime_from_string(item['targetStartTime'])
            target_end_time = self._datetime_from_string(item['targetEndTime'])

            splitting_times = int(
                (target_end_time - target_start_time).total_seconds() / (min_workplan_task_duration * 60))

            for x in range(splitting_times):
                new_item = copy.deepcopy(item)
                new_start_time = target_start_time + timedelta(minutes=x * min_workplan_task_duration)
                new_item['targetStartTime'] = self._datetime2string(new_start_time)
                new_end_time = target_start_time + timedelta(minutes=(x + 1) * min_workplan_task_duration)
                new_item['targetEndTime'] = self._datetime2string(new_end_time)
                new_item['agents_reqd'] = item['agents_reqd']
                new_forecast.append(copy.deepcopy(new_item))
        return new_forecast

    def _merge_forecast_intervals(self, duration_to_align_to):
        new_forecast = []
        new_item_flag = True
        for item in self.forecast:
            target_start_time = self._datetime_from_string(item['targetStartTime'])
            target_end_time = self._datetime_from_string(item['targetEndTime'])

            if new_item_flag:
                new_item = copy.deepcopy(item)
                new_item['agents_reqd'] = 0
                new_end_time = target_start_time + timedelta(minutes=duration_to_align_to)
                new_item_flag = False

            if new_end_time >= target_end_time:
                new_item['agents_reqd'] += item['agents_reqd']

            if new_end_time == target_end_time:
                new_item['targetEndTime'] = self._datetime2string(new_end_time)
                new_forecast.append(copy.deepcopy(new_item))
                new_item_flag = True
        return new_forecast

    def _align_workplan_with_new_min_intervals(self, duration_to_align_to):
        # not using for now

        new_workplan = []

        # align workplan intervals
        for item_workplan in self.workplan:
            new_item_workplan = copy.deepcopy(item_workplan)
            window_start_time = self._time_from_string(item_workplan['windowStartTime'])
            window_end_time = self._time_from_string(item_workplan['windowEndTime'])

            common_date = datetime(2000, 1, 1)
            start_datetime = datetime.combine(common_date, window_start_time)
            end_datetime = datetime.combine(common_date, window_end_time)

            window_for_task = self._seconds2minutes((end_datetime - start_datetime).total_seconds())
            new_task_duration = int((item_workplan['taskLength']))

            if new_task_duration == 0:
                new_workplan.append(new_item_workplan)
                continue
            elif window_for_task < duration_to_align_to:
                new_task_duration = window_for_task * 60
            elif duration_to_align_to > new_task_duration / 60:
                new_task_duration = duration_to_align_to * 60

            new_item_workplan['taskLength'] = str(new_task_duration)
            new_workplan.append(new_item_workplan)

        return new_workplan

    def _align_duration_in_forecast(self, min_forecast_duration: int, min_workplan_task_duration: int,
                                    duration_to_align_to: int) -> None:
        """
        Function that adjusts forecast intervals given input interval duration duration_to_align_to.
        For example if forecast duration is 30 minutes and duration_to_align_to equals to 15 minutes,
        then each forecast interval will be splittet into 2 intervals.
        """
        self.raw_forecast = copy.deepcopy(self.forecast)

        if min_forecast_duration != duration_to_align_to and min_workplan_task_duration != duration_to_align_to:
            # Scenario where forecast intervals might need merging and workplan task length extended to align
            raise Exception("Not implemented yet merge_forecast_intervals_and_align_workplan")
            # self.forecast = self._merge_forecast_intervals(duration_to_align_to)
            # self.workplan = self._align_workplan_with_new_min_intervals(duration_to_align_to)

        if min_forecast_duration > min_workplan_task_duration:
            # Scenario where forecast intervals might need splitting to align
            self.forecast = self._split_forecast_intervals(min_workplan_task_duration)
        else:
            # Scenario where forecast intervals might need merging to align
            self.forecast = self._merge_forecast_intervals(min_workplan_task_duration)

    def _align_workplan_forecast_durations(self):
        def _get_min_duration_from_workplan():
            is_time_from_window = False
            unique_minutes = set()

            for col in ['windowStartTime', 'windowEndTime']:
                minutes = [int(item[col].split(':')[1]) for item in self.workplan]
                minutes = list(set([item for item in minutes if item > 0]))
                unique_minutes.update(minutes)
            unique_minutes = list(unique_minutes)

            if len(unique_minutes):
                min_duration = gcd(*unique_minutes) if len(unique_minutes) == 2 else min(unique_minutes)
                is_time_from_window = True

            workplan_tasks_duration = [int(item['taskLength']) for item in self.get_workplan() if item['taskLength'] > 0]
            if workplan_tasks_duration:
                if is_time_from_window:
                    min_duration = min(self._seconds2minutes(min(workplan_tasks_duration)), min_duration)
                else:
                    min_duration = self._seconds2minutes(min(workplan_tasks_duration))

            return min_duration

        # Getting minimal interval duration from forecast
        forecast_durations = [self._datetime_from_string(item['targetEndTime']) - \
                              self._datetime_from_string(item['targetStartTime']) for item in self.forecast]

        min_forecast_duration = int(self._seconds2minutes(min(forecast_durations).seconds))

        # Getting minimal interval duration from workplan
        try:
            min_workplan_task_duration = _get_min_duration_from_workplan()
        except UnboundLocalError:
            # for some reasons we cannot determine the duration (for example only onque task in workplan)
            min_workplan_task_duration = min_forecast_duration
        self.min_workplan_task_duration = min_workplan_task_duration

        # Find least common multiple between minimal workplan task duration
        # and minimal forecast interval duration
        common_duration = lcm(min_forecast_duration, min_workplan_task_duration)

        if min_forecast_duration != common_duration or min_workplan_task_duration != common_duration:
            self._align_duration_in_forecast(min_forecast_duration, min_workplan_task_duration, common_duration)

        if ((min_workplan_task_duration % min_forecast_duration == 0) or
                (min_forecast_duration % min_workplan_task_duration == 0)):
            self.interval_length = min_workplan_task_duration
        else:
            # lcm not working for now
            self.interval_length = common_duration

        return min_workplan_task_duration, min_forecast_duration

    # ======= PUBLIC getters and setters (with implementations) ================

    def get_name(self) -> str:
        """return the readable name for the algorithm"""
        return self.name

    def get_description(self) -> str:
        """return the readable description of the algorithm"""
        return self.description

    def get_shift_names(self) -> list:
        shift_names = self.schedule_days.keys()
        return shift_names

    def set_schedulerequest(self, schedrequest_json: str) -> None:
        if schedrequest_json is None:
            raise EmptyInputError("schedrequest JSON data is empty")
        schedrequest_json = schedrequest_json[0]
        self.schedulerequest = schedrequest_json
        start_date_str = schedrequest_json['startTimestamp']
        end_date_str = schedrequest_json['endTimestamp']
        # set self.{start_date, end_date} instance variables
        self.schedulerequest_start_date = datetime.strptime(start_date_str, FORECASTDATEFORMAT)
        self.schedulerequest_end_date = datetime.strptime(end_date_str, FORECASTDATEFORMAT)
        self._set_schedule_start_end_dates(start_date_str, end_date_str)
        log_message("debug", f"here58a: schedule start date ={self.schedule_start_date}, "
                    + f"schedule_enddate = {self.schedule_end_date}")
        log_message("info", "schedule request JSON data fed to algorithm")

    def get_schedulerequest(self) -> str:
        return self.schedulerequest

    def get_forecast_start(self) -> str:
        if not self.forecast_start:
            self.forecast_start = self.forecast[0]['startDate']
        return self.forecast_start

    def set_schedule_name(self, name: str) -> None:
        self.schedule_name = name

    def get_schedule_name(self) -> str:
        return self.schedule_name

    def set_schedule_description(self, description: str) -> None:
        self.schedule_description = description

    def get_schedule_description(self) -> str:
        return self.schedule_description

    def set_agent_shifts_optimal_feasible_status(self, status: str) -> None:
        """used to remember the linear programming status for agent-shifts scheduling"""
        self.agent_shifts_optimal_feasible_status = status

    def set_agent_tasks_optimal_feasible_status(self, shift_name, status) -> None:
        self.agent_tasks_optimal_feasible_status[shift_name] = status

    def get_agent_tasks_optimal_feasible_status(self) -> dict:
        """get the scheduling status for all the shifts"""
        return self.agent_tasks_optimal_feasible_status

    def get_shifts_error_messages(self) -> dict:
        return self.shifts_error_messages

    def set_shift_error_messages(self, shift_name: str, error_key: str, message: str) -> None:
        self.shifts_error_messages[shift_name][error_key] = message

    def set_workplan(self, workplan: str) -> None:
        if workplan is None:
            raise EmptyInputError("workplan JSON data is empty.")

        time_format = '%H:%M:%S'
        sorted_workplan = sorted(workplan, key=lambda k: (datetime.strptime(k['absoluteStartTime'], time_format)))
        self.workplan = sorted_workplan
        # self._get_workplan_shifts()
        log_message("info", "workplan JSON data fed to algorithm")

    def get_workplan(self) -> str:
        return self.workplan

    def set_workgroup_agents(self, allagents: str) -> None:
        """process allagents JSON data and build a map of real agent identities <=> agent-token"""
        if allagents is None:
            raise EmptyInputError("allagents JSON data is empty")

        self.agents_to_agenttokens_map = {}
        worplan_agent_map = {}
        agents = collections.OrderedDict()
        counter = 0
        for agent in allagents:
            if agent['state'] == 'active':
                # create mapping between real agents and agent tokens
                token = f'agent{counter:04}'  # handle up to 9K agents
                agent_id = agent['agentId']
                agent_worgroup_id = agent['workgroupId']
                agent_workplan_id = agent['workplan_id']
                if agent_workplan_id not in worplan_agent_map:
                    worplan_agent_map[agent_workplan_id] = []
                worplan_agent_map[agent_workplan_id].append(token)
                self.agents_to_agenttokens_map[agent_id] = token

                agents[token] = {
                    'token': token,
                    'agent_id': agent_id,
                    'worgroup_id': agent_worgroup_id,
                    'workplan_id': agent_workplan_id
                }
                counter += 1
        self.agents = agents
        self.worplan_agent_map = worplan_agent_map
        log_message("info", "allagents JSON data fed to algorithm")

    def get_agentid_given_agenttoken(self, token: str) -> str:
        agent_id = self.agents[token]['agent_id']
        return agent_id

    def get_workgroupid_given_agenttoken(self, token: str) -> str:
        agent_id = self.agents[token]['worgroup_id']
        return agent_id

    def get_workplanid_given_agenttoken(self, token: str) -> str:
        workplan_id = self.agents[token]['workplan_id']
        return workplan_id

    def set_taskdetails(self, taskdetails: str) -> None:
        """
        Feed the taskdetails.json data to the algorithm.
        Creates a bi-directional mapping between tasks and task tokens, allowing the
        scheduler to work with tokens, but supporting the translation of tokens back
        into task definitions.
        """
        if taskdetails is None:
            raise EmptyInputError("taskdetails JSON data is empty")
        self.taskdetails = taskdetails
        log_message("info", "task details JSON fed to algorithm")

    def get_taskdetails(self) -> str:
        return self.taskdetails

    def get_agent_shifts_optimal_feasible_status(self) -> str:
        """used to remember the linear programming status for agent-shifts scheduling"""
        return self.agent_shifts_optimal_feasible_status

    def set_forecast(self, forecast: dict, quantile: str) -> None:
        if forecast is None:
            raise EmptyInputError("forecast JSON data is empty")
        if quantile is None:
            raise EmptyInputError("quantile must not be empty")
        """ forecast JSON will contain the quantile as 'forecast_type' """
        log_message("debug", f"here56a: type(forecast) = {type(forecast)}")
        self.quantile = quantile
        # extract only the specified quantile entries
        self.forecast = [interval for interval in forecast if interval['forecast_type'] == quantile]
        # self._set_forecast_intervals()
        start_date_str = self.forecast[0]['targetStartTime']
        end_date_str = self.forecast[-1]['targetEndTime']
        log_message("debug", f"here70a1: forecast = {self.forecast}")

        # set self.forecast_start_date and self.forecast_end_date datetime values
        self.forecast_start_date = datetime.strptime(start_date_str, FORECASTDATETIMEFORMAT)
        self.forecast_end_date = datetime.strptime(end_date_str, FORECASTDATETIMEFORMAT)
        self.quantile = quantile
        self._determine_num_weeks()  # records as a side effect
        log_message("debug", f"here70a2 forecast start = {self.forecast_start_date}, "
                    + f"forecast end = {self.forecast_end_date}")
        log_message("info", "forecast JSON data fed to algorithm")

    def set_schedule_config(self, config: dict) -> None:
        """ json with config data, such as interval duration and other"""
        interval_duration = config['interval']
        interval_duration = int(interval_duration.replace('m', ''))
        self.interval_length = interval_duration
        self.surplus = False
        schedule_config = config.get('scheduleConfig', None)
        if schedule_config is not None:
            self.surplus = schedule_config.get("surplus", False)

    def get_interval_length(self):
        """Return interval length, default value is 15 minutes"""
        if self.interval_length is None:
            return 15
        return self.interval_length

    def set_rules(self, rules: dict):
        """accept and process the rules JSON data"""
        self.rules = rules  # save the original just in case needed

        # iterate thru the rules, indexing by ruleName and max/min/default
        rules = collections.defaultdict(dict)
        for rule in self.rules:

            rid = rule['ruleId']
            rname = rule['ruleName'].replace('  ', ' ').replace(' ', '_')
            if rname == 'working_hours':
                rname = rname + '_' + rule['ruleUnit']
            boundary = rule['ruleBoundary']
            value = rule['ruleValue']
            workgroupid = rule['workgroupId']
            # TODO: correct the name of the attribute in future

            rules[rname]['rule_target'] = rule['ruleUnit']
            rules[rname]['rule_id'] = rid

            # TODO: if needed, get the other attribures

            if 'staff' in rname:
                unit = 'count'
                rules[rname]['rule_applied_to'] = 'sum'
                rules[rname]['rule_aggregation'] = 'agent'
                rules[rname]['rule_variable'] = 'work'

            elif 'consecutive' in rname:
                unit = 'day'
                rules[rname]['rule_applied_to'] = 'seq'
                rules[rname]['rule_aggregation'] = 'time'

                if 'working' in rname:
                    rules[rname]['rule_variable'] = 'work'
                else:
                    rules[rname]['rule_variable'] = 'rest'

            elif 'hours' in rname:
                unit = 'hour'
                rules[rname]['rule_applied_to'] = 'sum'
                rules[rname]['rule_aggregation'] = 'time'
                rules[rname]['rule_variable'] = 'work'

            else:
                unit = 'hour'
                rules[rname]['rule_applied_to'] = 'seq'
                rules[rname]['rule_aggregation'] = 'time'
                rules[rname]['rule_variable'] = 'rest'
            if boundary not in rules[rname]:
                rules[rname][boundary] = []
            rules[rname][boundary].append(
                {
                    'rid': rid,
                    'workgroupid': workgroupid,
                    'value': value,
                    'unit': unit
                }
            )

        self.rules_indexed = rules

    def get_rules(self) -> dict:
        return self.rules

    def set_num_weeks(self, num_weeks: int) -> None:
        self.num_weeks = num_weeks

    def get_num_weeks(self) -> int:
        if self.num_weeks == None:
            self._determine_num_weeks()
        return self.num_weeks

    # def set_shifts_per_day( self ) -> None:
    # TODO: is this needed or doe it need to be changed?
    # self.shifts_per_day = count
    # assert count > 0
    # assert self.num_weeks>0
    # assert self.shifts_per_day > 0
    # self._create_shift_names( self.num_weeks, self.shifts_per_day )
    # self._determine_num_shifts_per_day()

    def get_shifts_per_day(self) -> int:
        if self.shifts_per_day == None:
            self._determine_num_shifts_per_day()
        return self.shifts_per_day

    def get_agents(self) -> list:
        return self.agents

    def get_agents_tokens(self) -> list:
        return list(self.agents.keys())

    def get_num_agents(self) -> int:
        if self.agents == None:
            self._determine_agents_list_from_agents_json()
        num_agents = len(self.agents)
        return num_agents

    def get_shift_intervals(self, shift_name: str) -> str:
        """given a shift name, return the corresponding list of time intervals"""
        shift_intervals_list = []
        intervals = self.schedule_days[shift_name]['intervals']
        for interval in intervals:
            interval_name = interval[0] + ' - ' + interval[1]
            shift_intervals_list.append(interval_name)
        return shift_intervals_list

    def get_shift_tasks(self, shift_name: str) -> str:
        """given a shift name, return the corresponding list of tasks
        with relevant time slots"""
        return self.schedule_days[shift_name]['tasks']

    def get_agent_shifts_schedule(self) -> str:
        """
        return the generated agent X shift -> {Working, Home} allocation enhanced in with dates
        and start/end times

        returns a data structure like:
        {
       "SHIFT01": {
          "date": "2023-01-23",
          "dow": "MON",
          "start_time": "09:00:00",
          "end_time": "18:00:00",
          "quantile": "p80",
          "max_predicted_shift_agents": 4,
          "agent_statuses": {
             "04e9bbca-f958-4571-b81c-320aec30bfb0": "W",
             "0fe0272a-69c9-4436-b784-5355eb795f10": "W",
             . . .
             "de28fefa-b77d-4695-a6b4-00b8231916fb": "W"
          }
       },
       "SHIFT02": {
          "date": "2023-01-24",
          "dow": "TUE",
          "start_time": "09:00:00",
          "end_time": "18:00:00",
          "quantile": "p80",
          "max_predicted_shift_agents": 4,
          "agent_statuses": {
             "04e9bbca-f958-4571-b81c-320aec30bfb0": "W",
             "0fe0272a-69c9-4436-b784-5355eb795f10": "W",
              . . .
             "e659255e-43ec-43df-86c4-c00fc648ff3c": "W"
          }
       },
       ...
        """
        schedule = {}
        # self._determine_num_shifts_per_day()
        log_message("debug", f"here55a: type(self.scheduled_agent_shifts)={type(self.scheduled_agent_shifts)}")
        shift_details = self.schedule_days

        for shift_name in self.scheduled_agent_shifts.keys():
            log_message("debug", f"here55a1: shift_name = {shift_name}")
            shift = self.scheduled_agent_shifts[shift_name]
            details = shift_details[shift_name]
            log_message("debug", f"here55a2: shift={shift}")
            log_message("debug", f"here55a3: details = {details}")
            if 'start' not in details.keys():
                continue
            thedate = self._strip_minutes_seconds(details['start'])
            dow = details['dow']
            log_message("debug", f"here55a4: thedate = {thedate}, dow={dow}")
            start_time = self._strip_year_from_str(details['start'])
            end_time = self._strip_year_from_str(details['end'])

            schedule[shift_name] = {
                'date': thedate, 'dow': dow, 'start_time': start_time, 'end_time': end_time,
                'quantile': details['quantile'],
                'max_predicted_shift_agents': details['max_predicted_shift_agents'],
                'agent_statuses': {}
            }
            log_message("debug", f"here55a4: schedule[shift_name] = {schedule[shift_name]}")
            agent_statuses = {
                agent: status for (agent, status) in self.scheduled_agent_shifts[shift_name].items()
                if status == self._get_symbol_working()
            }
            agent_id_statuses = {}
            log_message("debug", f"here55a5: agent_statuses = {agent_statuses}")

            # map agent tokens back to real agentIds:
            for agent in agent_statuses.keys():
                agentId = self.get_agentid_given_agenttoken(agent)
                agent_status = agent_statuses[agent]
                agent_id_statuses[agentId] = agent_status

            schedule[shift_name]['agent_statuses'] = agent_id_statuses
            log_message("debug", f"here55a6: schedule[shift_name]={schedule[shift_name]}")

        return schedule

    def status2string(self, status: int) -> str:
        return self.status2string_map[status]

    def get_agent_tasks_schedule(self) -> str:  # returns JSON
        """
        Returns the time-interval X agent activity schedule in JSON format with agentIds
        instead of tokens.
        Converts shift-activites into a list of records of form: (see https://bit.ly/3yHeFaf)
            [
               {
                  "shift": "SHIFT01",
                  "dow": "MON",
                  "date": "2023-01-23",
                  "workgroup_id": [123, ...]
                  "quantile": "p80",
                  "max_predicted_shift_agents": 4,
                  "agent-tasks": [
                     {
                        "agentId": "04e9bbca-f958-4571-b81c-320aec30bfb0",
                        "tasks": [
                           {
                              "interval": "09:00-09:15",
                              "taskId": "65"
                           },
                           {
                              "interval": "09:15-09:30",
                              "taskId": "65"
                           },
                           . . .
                           {
                              "interval": "17:45-18:00",
                              "taskId": "65"
                           }
                        ]
                     },
                     {
                        "agentId": "0fe0272a-69c9-4436-b784-5355eb795f10",
                        "tasks": [
                           {
                              "interval": "09:00-09:15",
                              "taskId": "65"
                           },
                           . . .
                           {
                              "interval": "17:45-18:00",
                              "taskId": "65"
                           }
                        ]
                     },
                     . . .
                  ]
               },
               {
                  "shift": "SHIFT02",
                  "dow": "TUE",
                  "date": "2023-01-24",
                  "quantile": "p80",
                  "max_predicted_shift_agents": 4,
                  "agent-tasks": [
                     {
                        "agentId": "04e9bbca-f958-4571-b81c-320aec30bfb0",
                        "tasks": [
                           {
                              "interval": "09:00-09:15",
                              "taskId": "65"
                           },
                           . . .
                        ]
                     }
               }
               . . .
            ]
        """
        shifts = self.get_shift_names()
        feasible_status = self.get_agent_tasks_optimal_feasible_status()
        shifts_error_messages = self.get_shifts_error_messages()
        log_message("debug", f"here46a: shifts={shifts}")
        schedule = []
        log_message("debug", f"here46b: self.")

        for shift_name in shifts:
            details = self.schedule_days[shift_name]
            log_message("debug", f"here46a: details = {details}")
            shift_record = {
                "shift": shift_name,
                "dow": details['dow'],
                "date": self._strip_minutes_seconds(details['start']),
                "workgroup_id": details['workgroup_id'],
                "workplan_id": details['workplan_id'],
                "quantile": details['quantile'],
                "feasible_status": feasible_status[shift_name],
                "shift_feasibility_explanation": shifts_error_messages[shift_name],
                "max_predicted_shift_agents": details['max_predicted_shift_agents'],
                "agent-tasks": []
            }
            df = self.scheduled_agent_tasks[shift_name]

            log_message("debug", f"here53b: df={df}")
            agents = list(df)

            # map agent tokens back to agentId's
            for agent in agents:
                agentId = self.get_agentid_given_agenttoken(agent)
                workgroup_id = self.get_workgroupid_given_agenttoken(agent)
                workplan_id = self.get_workplanid_given_agenttoken(agent)
                tasks = []
                log_message("debug", f"here53b2: collecting tasks for agent {agent}")
                agent_tasks = df[agent][:]
                log_message("debug",
                            f"here53c1: for agent {agent}, shape(agent_tasks)={agent_tasks.shape}, type(agent_tasks={type(agent_tasks)}")

                key = f"{workplan_id}/{details['dow']}/{details['start'].split()[-1]}/{details['end'].split()[-1]}"
                tasks_details = self.workplan_tasks_details[key]

                for interval, task_id in agent_tasks.items():
                    interval_split = interval.split(" ")
                    interval_start, interval_end = (self._strip_seconds(interval_split[1]),
                                                    self._strip_seconds(interval_split[4]))

                    task_details = tasks_details[task_id]
                    # workplan_id = task_details["workplan_id"]
                    shift_day_id = task_details["shift_day_id"]
                    shift_profile_id = task_details["shift_profile_id"]
                    shift_days2tasks_id = task_details["shift_days2tasks_id"]

                    task_rec = {
                        "interval": interval_start + '-' + interval_end,
                        "taskId": task_id,
                        "workplanId": workplan_id,
                        "shiftDayId": shift_day_id,
                        "shiftProfileId": shift_profile_id,
                        "shiftdays2tasksId": shift_days2tasks_id
                    }
                    tasks.append(task_rec)

                shift_record["agent-tasks"].append({"agentId": agentId, "tasks": tasks, "workgroup_id": workgroup_id})
                log_message("debug", f"here53c4: agent {agent} has tasks {shift_record['agent-tasks'][0]}")
            schedule.append(shift_record)

        schedule_json = schedule
        return schedule_json

    def fitness_score(self) -> int:
        """class method to compute a score that reflects how well the algorithm performed"""
        # this is a superclass method that uses our AlgoScorer module
        scorer = AlgoScorer()
        scorer.set_rules(self.get_rules())
        scorer.set_forecast(self.get_forecast())
        return scorer.calc_score()

    # ========== PUBLIC methods to be implemented by concrete scheduling algorithms ============

    @abstractmethod
    def get_forecast(self) -> str:
        """the forecast that was set as input the algo"""
        pass

    @abstractmethod
    def get_violated_constraints(self) -> str:
        """
        return JSON with the set of constraints that were not satisfied
        """
        pass

    @abstractmethod
    def monitor_progress(self, callback: Callable) -> str:
        """provide periodic progress statements to a client's callback function"""
        pass

    @abstractmethod
    def compute_scheduled_agent_shifts(self):
        """
        using the previously provided inputs, generate the agent X shift -> {Working, Home} allocation
        """
        pass

    @abstractmethod
    def compute_scheduled_agent_tasks(self) -> None:
        """schedule the onqueue, training, break, meal break, meeting activities of agents"""
        pass
