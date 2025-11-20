To Do's for Productionizing Ashay's PuLP CBC Scheduler Algorithm for Scheduler Service
========================================================================================

1. (**done**) suppress the verbosity of the CBC solver for PuLP
	1. (**done**) review the [How to configure a solver in PuLP](https://bit.ly/3GY1Ehn)

1. (**done**) get Ashay's code running to completion as a single Python script

1. (**done**) improve agent_scheduling() function names to convey which type of scheduling they do (i.e. working/free per shift vs activity-type per 15-min interval).  
	* (**done**) We need a method to compute the agent X shift on/off schedule; and 
	* (**done**) we need a method to compute the time-interval X agent activities schedule

1. structure ISchedulerAlgorithm class and concrete algorithm plugin code to accept input parameters (constraint inputs):
	1. (**done**) feed algo plugin with `taskdetails.json` data
	1. (**done**) feed algo plugin with `workplan.json` data
	1. (**done**) get set of agent names from workgroup data -- create map of input "agentId"<=> algo-internal agent# so that after schedules generated, can be reported with the original agentId's.
	1. (**done**) Task details data
	1. (**done**) forecast (including date, time interval, and number of agents_reqd, quantile)
	1. (**done**) rules
	1. (**done**) number of shifts per day   (get from the workplan?)
	1. (**done**) number of weeks out to generate a schedule, starting with Monday (day 0)
	1. (**done**) the start date for the schedule to start  (test with relative to current time)
		1. (**done**) ensure start date is on a Monday
	1. timezone ??? {need that data to be recorded in the WFM db}  See Gayetri (Confluence) for details.  See WFM-also 1169.

1. (**done**) for each of the above, feed the JSON data in it's entirety to the algo, then let the algo parse / filter / otherwise process it for its' own needs.  The standard feeding methods are to be implemented in the SchedulerAlgorithmInterface as public methods.

1. (**done**) all algo plugins should use the same standardized days-of-week and shift-names.

1. (**done**) Rename `get_scheduled_shift_activities()` to `get_agent_activities_schedule()`

1. (**done**) make sure the agent X shift schedule can be retrieved in JSON format.

1. (**done**) fix the missing time intervals from the time-interval X agent activity schedule

1. (**done**) ensure proper JSON output for the agent x shift schedule, including WFM agentID's rather than agent tokens, and the actual dates and shift start/end values for each shift. 

1. confirm that multiple shifts (max 3 per day) can be handled in the generated working/off agent statuses.

1. include date's for the dow entries in the agent tasks schedule.

1. fix the empty time-interval x agent activities

1. Make sure the get_*_schedule() methods are returning proper JSON

1. (**done**) be able to iterate through matching forecast time intervals and schedule time intervals

1. (**done**) PuLP1.py to run to completion with the current hard-coded constraints before R13 modifying to respond to read-in rules / constraints.

1. (**done**) the set of shifts to be scheduled with agent interval activities is to be driven by the input workplan.

1. implement logic that translates `rules.json` into PuLP constraints.

1. (**done**) Need to support retrieval of the scheduler inputs by a client for reporting / logging purposes.

1. (**done**) make sure the schedule is at 15-min granularity

1. (**done**) fix agent tasks schedule output content that shows MON1 time schedules:
	
				{
				    "interval": "17:45-18:00",
				    "task": "Q"
				},
				{
				    "interval": "09:00-09:15",
				    "task": "**MON1**"
				},
				{
				    "interval": "09:15-09:30",
				    "task": "**MON1**"
				},
				{

1. (**done**) fix "too many time intervals" bug as indicated by this egrep on the `agent_tasks_schedule.json`:
payloads$ `egrep 'agent|\"interval\": \"17:45-18:00\"' agent_tasks_schedule.json` | more:

		"agent-tasks": [
		        "agent": "agent003",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		        "agent": "agent009",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		        "agent": "agent015",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		        "agent": "agent020",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		        "agent": "Shift",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		"agent-tasks": [
		        "agent": "agent000",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",
		        "agent": "agent004",
		                "interval": "17:45-18:00",
		                "interval": "17:45-18:00",

1. (**done**) convert input agent identifiers into agent tokens (e.g. agent002) for standardized internal use by the framework
	* during input of `workgroup` or set of agents, build a bi-directional map of agent id <=> agent-token (e.g. agent002)

1. (**done**) when returning the agent tasks schedule JSON, convert agent tokens (e.g. agent002) back into the corresponding WFM agentId values.

1. (**done**) clean out "here" print statements, and other debugging print() statements => make log_message() calls

1. implement method that given a shift id (e.g. MON1) it can return the set of agents that are working that shift.

1. make sure the shift_agents_map is based on the new agent work/off schedule.

1. need to leverage the data in the self.schedulerequest; e.g. the number of shifts and the dates.

1. (**done**) confirm that the JSON emitted is proper python dict's rather than strings

1. document separation of roles of Interface vs plugin/algo:  algo plugins focus on only computational algorithms, while Interface contains all the standardized data feeding, internal representation, and retrieving of results in standard format.

1. remove the agents_per_shift=4 constraint and replace with forecast-driven constraint

1. provide PEP 257 – Docstring Conventions for function defns

1. make use of unittest module and implement unit tests (https://bit.ly/3XpMPKo)

1. filter out logging of .venv message (e.g. along path of /home/ksteward/projects/skpi/wfm/successkpi-wfm-backend/algorithm-services/schedule-generation/.venv/)

1. add sanity checks on the inputs received by the algos.

1. after unit tests complete, refactor the code to improve.

1. (**done**) refactor so common data values / ref values are located in the interface class

1. (**done**) Adjust for assumption of one shift per day current forecasts

1. Work internally with abbreviated (single-letter) standard representations of things e.g. task activities, but have a way to expand when reporting or when providing a legend.

1. (**done**) convert Ashay's scheduler code into proper plugin implementing the SchedulerAlgorithmInterface.py

1. (**done**) Standardize the naming / referencing of days-of-week and shifts
	1. should be relative to some starting day

1. (**done**) standardize the symbols used to represent activities and document / logic-enforce this?
	1. allow for expansion to future activities

1. (**done**) Refactor the algorithm-agnostic imports, moving to the SchedulerAlgorithmInterface.py

1. figure out best way to package, organize, and deloy all code dependencies
	1. research best practices for packaging module dependencies for AWS python-based compute

1. document for future algorithm development the data members of the framework that each algorithm needs to bind to data.

1. ? make use of AWS AppConfig feature flags on scheduler plugins to control which ones are available to production vs development / QA

1. address all the FIXME and TODO code lines

1. ? implement CDK deployment of the scheduler compute.

1. ? wrap scheduler service in a Feature Flag using AWS AppConfig

