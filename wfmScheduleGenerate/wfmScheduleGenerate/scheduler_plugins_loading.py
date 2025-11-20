#!/usr/bin/env python3

# testing script for the instantiation and running of GoogleORSchedulerAlgorithm concrete
# Strategy.

import sys, os
sys.path.append(os.path.join(os.path.dirname(__file__), '.', 'lib'))
sys.path.append(os.path.join(os.path.dirname(__file__), '.', 'src'))
import lib

from datetime import timedelta, datetime
from time import perf_counter
from contextlib import contextmanager

from lib.SchedulerAlgorithmInterface import ISchedulerAlgorithm
import json


@contextmanager
def catchtime() -> float:
	"""
	A context manager to catch the elapsed time of the block.
	Example Usage:
	```
	with catchtime() as t:
		print("My cool code is running...")
		sleep(1)
		print("Exec time: {} sec".format(t()))
	```
	"""
	start = perf_counter()
	yield lambda: perf_counter() - start

DATALOCATION = 'payloads'   # NOTE: real code will get JSON data from WFM db

AGENTS_WORKING_OFF_SHIFTS_SCHEDULE_JSON_FILE = DATALOCATION + '/' + 'scheduled_agent_shifts.json'
AGENTS_TASKS_SCHEDULE_JSON_FILE = DATALOCATION + '/' + 'scheduled_agent_tasks.json'

# get the list of algorithm plugins
print( "scanning for plugins..." )
plugins = ISchedulerAlgorithm.scan_plugins()
print( f"found plugins: {plugins}" )

# for testing, let's go with one specific one.
plugins = [ 'PuLP2' ]   # limit it to PuLP1 for now
print( f"focusing on one specific one: {plugins}" )

# TODO: the following should really use the unittest python module to confirm working functionality

for plugin in plugins:

	# Set and Get scheduler inputs and type check them

	# use name to load & create algo instance
	my_algo = ISchedulerAlgorithm.load_algo_instance( plugin )  
	algo_name = my_algo.get_name()
	algo_description = my_algo.get_description()
	print( f"\n\n\n...about to execute the \"{algo_name}\", \ndescription: \"{algo_description}\" ...\n")


	# feed schedule request JSON to the algo plugin
	with open(f'{DATALOCATION}/schedulerequest.json' ) as sr:
		schedulerequest = json.load(sr)
	my_algo.set_schedulerequest( schedulerequest )

	# feed workplan to the algo   (prod version will fetch from WFM db)
	with open( f"{DATALOCATION}/workplan.json" ) as wp:
		workplan = json.load(wp)
	my_algo.set_workplan( workplan )

	# feed workgroup agents to the algo (prod version will fetch from WFM db)
	# FIXME: the JSON files provided for workplan and allagents don't support a JOIN; we thus
	#    assume the workgroup agents provided MUST be assigned to the workplan.
	with open( f"{DATALOCATION}/allagents.json" ) as aa:
		allagents = json.load(aa)
	my_algo.set_workgroup_agents( allagents )

	timeofftaskdetails_file = f'{DATALOCATION}/timeofftaskdetails.json'
	if os.path.exists(timeofftaskdetails_file):
		with open(timeofftaskdetails_file, 'r' ) as f:
			timeofftaskdetails = json.load(f)
		my_algo.set_timeoff_agents( timeofftaskdetails )

	# load in rules from file
	with open( f'{DATALOCATION}/rules.json') as r:
		rules = json.load(r)
	my_algo.set_rules( rules )
	
	# load in the task details
	with open( f'{DATALOCATION}/taskdetails.json' ) as td:
		taskdetails = json.load( td )
	my_algo.set_taskdetails( taskdetails )
  
#	my_algo.set_schedule_start_end_dates( '2/2/2023', '2/28/2023' )

	# provide a forecast of time : # agents needed
	# with open( f'{DATALOCATION}/forecastDetails.json', 'r' ) as f:
	with open( f'{DATALOCATION}/forecast.json', 'r' ) as f:
		forecast = json.load(f)
	quantile = "p80"      # for testing  Note: the forecastDetails.json contains all quantiles. Use selects 1
	my_algo.set_forecast( forecast, quantile )

	if os.path.isfile('{DATALOCATION}/wfmConfig.json') :
		with open( f'{DATALOCATION}/wfmConfig.json', 'r' ) as f:
			wfmConfig = json.load(f)
		my_algo.set_schedule_config(wfmConfig)

	# given the above inputs, execute to generate the agent X day-shifts work/no-work schedule

	print( "\n\n======= agent X shifts working/off schedule ===================================")
	# num_weeks = my_algo.get_num_weeks()    # WRONG!
	# num_shifts = my_algo.get_shifts_per_day()    # keep/delete ?
	# num_agents = my_algo.get_num_agents()    # modify or delete ?
	# print( f"For {num_weeks} week(s) and {num_shifts} shifts per day and {num_agents} agents ...")

	my_algo.compute_scheduled_agent_shifts()
	print( "agent X shifts working/off schedule computed.")

	agent_shifts_schedule = my_algo.get_agent_shifts_schedule()
	with open( AGENTS_WORKING_OFF_SHIFTS_SCHEDULE_JSON_FILE, 'w' ) as fwos:
		json.dump( agent_shifts_schedule, fwos, indent=3 )
	print( f"agent X shifts working/off schedule written to {AGENTS_WORKING_OFF_SHIFTS_SCHEDULE_JSON_FILE}")
	status_agent_shifts = my_algo.get_agent_shifts_optimal_feasible_status()
	print( f"\nconstraint satisfaction: {status_agent_shifts}")

	# Check which constraints are infeasible for problem 1
	infeasible_constraints = my_algo.compute_infeasible_constraints_prob1(force=False)
	print(f"infiesable constraints: {infeasible_constraints}")
 
	# generate time-interval X agent tasks schedule
	print( "\n\n======= time-interval X agent tasks schedule ===============================")
	my_algo.compute_scheduled_agent_tasks()
	print( "agent X time-interval tasks schedule computed.")
	scheduled_activities_json = my_algo.get_agent_tasks_schedule()
	with open( AGENTS_TASKS_SCHEDULE_JSON_FILE, 'w' ) as fats:
		json.dump( scheduled_activities_json, fats, indent=3 )
	print( f"agent X time-interval tasks schedule written to {AGENTS_TASKS_SCHEDULE_JSON_FILE}")
	status_agent_tasks = my_algo.get_agent_tasks_optimal_feasible_status()
	print( "\nconstraint satisfaction:")
	[print(f"{k}: {v}") for k, v in status_agent_tasks.items()]

	# # Check which constraints are infeasible for problem 2
	# infeasible_constraints = my_algo.compute_infeasible_constraints_prob2()
	# print(f"infiesable constraints:")
	#
	# for shift_name, infeasible_rules in infeasible_constraints.items():
	# 	print(f"{shift_name}: {json.dumps(infeasible_rules, indent=2)}\n")