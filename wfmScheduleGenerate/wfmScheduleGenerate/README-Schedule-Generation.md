<h2><img src="https://successkpi.atlassian.net/rest/api/2/universal_avatar/view/type/project/avatar/10569?size=large">  WFM</h2>

Scheduler Algorithm Productionization
=====================================

*last modified: 2023-02-02*

If new to Markdown syntax, see this [Basic Markdown Syntax](https://www.markdownguide.org/basic-syntax/) summary
<br>
<br>

## Some history
The WFM team pursued development of a capability for intelligent automated schedule generation by:

* having two different developers work on prototyping scheduler algorithms, outside of WFM, based on sophisticated [Linear Programming](https://en.wikipedia.org/wiki/Linear_programming) or [Operations Research](https://en.wikipedia.org/wiki/Operations_research) frameworks

* while that development was occuring outside of WFM, other developers created a Scheduler [mock service](https://en.wikipedia.org/wiki/Mock_object) within WFM that basically tried to simulate everything (in a lambda function) related to a scheduling service *without* a working algorithm:  i.e. data I/O, and simply returning a fake schedule.  It is essentially a placeholder for the real scheduler serivce yet to come

* still other developers, mostly UI developers, pushed ahead and developed scheduling-related UIs that worked with the scheduler mock service while waiting for the completion of the algorithms

With the two prototype scheduling algorithms now completed as this is being written, we are proceeding to *productionize* the algorithms and create an actual **Scheduler Service**.

## Understanding the real requirements of a Scheduler Service
Given that the two algorithm prototypes are our *initial* attempts, and given that scheduling is *complex* and a challenging problem, we anticipate that WFM will continue to improve scheduling algorithms over time.  Thus we desire an ability to easily, and with no rework to the rest of WFM, switch among algorithms.  Indeed, we may want to allow a user to dynamically (i.e. at run-time) switch available algorithms.  It has also been suggested that it might be desireable to load and run multiple schedule algorithms in parallel to generate a set of candidate schedules, with the Planner personna able to review and choose one schedule to go with.  This would be analogous to how WFM generates multiple Forecasts of call volumnes with different quantiles and lets the Planner choose which to use.

### Requirements to Address for the Scheduler Service Architecture

*The following are in no particular order except as they were thought of*

* (**done**) R01: Use Python object-oriented programming to enable higher abstraction level and ability to embed components easily in other code.

* (**done**) R02: Support dynamic (at runtime) loading of algorithms by name

* (**done**) R03: Support revealing the name and description of each algorithm to aid the user in selecting a preferred algorithm

* R04: Support computing a numerical score for each scheduler run to help in assessing how well it performed.

* R05: support loading of and running (in parallel) multiple scheduler algorithms which together with R04 might allow the user to select from among the various schedule results.

* (**done**) R06: algorithms should avoid database interactions and instead, other code will embed the algorithm and then provide db reads/writes to perform I/O on behalf of the algorithm.  The inputs will be provided to the algorithm plugin using the public Interface methods, and outputs will be retrieved from the plugin using the public Interface methods.  This provides for a cleaner *separation of concerns* and keeps the algorithm focused on scheduler logic.  It also helps in the consistent re-use of the data I/O logic for all algorithm runs.  The modularity provided by this will help with evolution of the systems as requirements change.

* R07: support scenario S029: Forecasts that are part of Schedule Requests and Generated Schedules can have more than one Queue.

* (**done**) R08: need to aggregate forecasted metrics per interval (AHT, Offered and Number of agents) for all the queues.  This may require rework of the forecast table schema and forecast retrieval API.  The scheduler needs each forecast metric record to have both a start and end timestamp to define the time interval.

* (**done**) R09: see <a href="https://successkpi.atlassian.net/wiki/spaces/SEO/pages/1925808159/Schedule#:~:text=Generating%20a%20schedule%3A%20Inputs%20needed%20for%20creating%20a%20schedule%20request%20%26%20schedule%20generation%3A" target="_blank">Schedules Confluence Page</a> Section *2. Generating a schedule: Inputs needed for creating a schedule request & schedule generation*

* (**done**) R10: an agent can have only one shift for a day.

* R11:  schedule request inputs need to be sanity checked (e.g. can't have a schedule which doesn’t belong to any agent, among others)

* (**done**) R12: all algo plugins should use the same shift names for consistency.  See also R17 below.

* R13: implement logic that translates `rules.json` into PuLP constraints.

* R14: Need to support retrieval of the scheduler inputs from algo plugin by client code for reporting / logging purposes.

* (**done**) R15: be able to support 15-min or 30-min intervals in the Forecast data and schedule request.

* R16: support the earliest / latest times for tasks

* (**done**) R17: standardize the dow's: MON TUE WED THU FRI SAT SUN and shifts <dow><int>

* (**done**) R18: confirm that the full set of attributes for workplan inputs are fed to algorithm.

* (**done**) R19: MVP will only support 1 shift, but we want the # shifts to be a variable that the scheduler service and it's algorithms can address.

* R20: inputs may not have all task types to be scheduled.  Need to be flexible, not hard-coded, as to the set of task types.

* R21: question: should we have concurrency controls on schedule runs to avoid swamping and high costs?

* R22: scheduler should ensure the # agents on_queue during a time (e.g. 15-min) interval is greater than or equal to the Forecast agents_reqd.

* R23: implement logging and log levels for an audit trail and logging / debugging.

* (**done**) R24: JSON inputs to all algorithm plugins to follow standardized formats, rather than unique to each algorithm.

* (**done**) R25: JSON outputs for all algorithms to be standardized, not unique to each algorithm.

* R26: need to track the run times of algorithms to understand performance.

* R27: convert the schedules into actual named workgroups, agents (name+email), start date, dates for the days in the schedule, for reporting.

* (**done**) R28: Read input values and map & convert to internal standard values in the algorithm interface.

* R29: automated unit tests to verify correct behavior and detect when things break.

* (**done**) R30: the schedule is to be forced to start on a Monday.

* R31: scheduling to take into account shrinkage and occupancy (both available in staffingforecast.json).

* R32: (future) schedule with knowledge of agents who are inactive / deleted.

* R33: need a cloud storage option to contain the various scheduler algorithm plugins.  There needs to be the ability to scan and report on available plugins.  Currently plugins are put in a subdirectory relative to the main script.

* R34: Perform mapping between tasks definitions and internal representations of tasks (e.g. categories)





## Architecting a Scheduler Service Framework
Given the challenging requirements mentioned above, and an expectation that we will continue to produce newer and better scheduling algorithms, we need an architecture that allows the scheduler algorithms to re-use or inherit common functionality that helps address the requirements mentioned above.  This would seem to imply a need for a framework that provides a *plug-in* architecture where multiple scheduling algorithms can be developed and added to WFM, that inherit common behavior to address the requirements, and support dynamic (at run-time) selection, loading, and running of the algorithms.  

Thus, the goal of this *Productionization* effort is to provide a framework that deals with most of these complex requirements so that engineers developing the *Scheduler Service* have an easier job because they can simply *embed* the productionized scheduler algorithm framework in a lighter-weight program that focuses on:

1. selecting a scheduler algorithm *plugin*
1. fetching inputs from the WFM database
1. feeding those inputs to the algorithm plugin
1. requesting the plugin generate schedules
1. fetching the generated schedules from the algorithm
1. writing the schedules to the WFM database

In this way (a *separation of concerns*) the plugin focuses on computation, while the surrounding scheduler services focuses on the data I/O on behalf of the algorithm plugin.

In order for a Scheduler Algorithm (SA) to be usable as a service in WFM, 
there are a number of needs to be addressed:

* encapsulation of the SA as a Python class so that it can be handled as a self-contained software component that can be embedded within a service

* implemented as a [Strategy design pattern](https://refactoring.guru/design-patterns/strategy)

* parameterize the currently hard-coded (in prototypes) inputs to the scheduler algorithms so that these can be set externally at run-time by code that interacts with the algorithm

* to enable us and users to judge whether one algorithm is better than another, we need to implement a scoring ability that looks at the schedule generated by each algorithm and computes a numerical (relative) score.  For more details, *see* **Scoring Scheduler Algorithms** *elsewhere in this document*

* gracefully handle and report failures

* allow the algorithms to report progress during execution so that this can be monitored by us and by users

* have an automated unit test available to demonstrate correctness

* choose the appropriate AWS compute service to allow for a) runs that exceed the 15-min window lambda functions; and b) parallel execution of multiple scheduler algorithms (or same algorithm with different constraints/inputs)

<br>
<br>

## Input Variables Algorithms Need to Use
**Note:** *Some of these could be provided as part of the configuration, while others can be
provided dynamically during invokation*

* workplan 

* workgroup and the agents that are members of

* Forecast details

* Number of shifts per day to schedule for

* set of activities (tasks):  ['Off', 'Short_break', 'On_queue', 'Training', 'Meal_break', 'Unassigned']

* max solve time

* ???


<br>
<br>


## Scheduler Service Architecture
Although we have 2 different initial MVP candidates of our Scheduler Algorithm, we know that the algorithm will continue to evolve as we receive additional requirements, and as we explore more ideas.  So we anticipate more iterations (evolution) of the Scheduler Algorithms.  To support this evolution, the architecture of the Scheduler Service will enable the easy switching among algorithms.  For this, we will follow the **Strategy** design pattern.  You can read details on it in [this web page](https://refactoring.guru/design-patterns/strategy).  A diagram showing the generic Strategy design pattern is below.

![Image](https://refactoring.guru/images/patterns/diagrams/strategy/structure-indexed.png?id=ff55c5a6273cf82a5667f3cab5b605c7)

<span style="background-color:red;">(1)</span> The Context maintains a reference to one of the concrete strategies and communicates with this object only via the strategy interface.

<span style="background-color:red;">(2)</span> The Strategy interface is common to all concrete strategies. It declares a method the context uses to execute a strategy.

<span style="background-color:red;">(3)</span> Concrete Strategies implement different variations of an algorithm the context uses.

<span style="background-color:red;">(4)</span> The context calls the execution method on the linked strategy object each time it needs to run the algorithm. The context doesn’t know what type of strategy it works with or how the algorithm is executed.

The Client creates a specific strategy object and passes it to the context. The context exposes a setter which lets clients replace the strategy associated with the context at runtime.

Although a concrete class (a Scheduler algorithm) must provide implementations of all abstract methods, the abstract base class (ISchedulerAlgorithm) can also provide implementations that can be inherited by the concrete algorithm classes (via super()). This allows common logic to be reused by placing it in the base class, but forces subclasses to provide an overriding method with (potentially) custom logic if required.

Since ABCWithConcreteImplementation() is an abstract base class, it is not possible to instantiate it to use it directly.






<br>
<br>

### Architecture Addressing the Scheduler Service Requirements:

* A01: To support R01, R02, and R05, we will implement a “plug-in” architecture for the dynamic (at runtime) loading and instantiating any of a set of scheduler algorithms

* A02: To support R03, each scheduler algorithm will specify `name` and `description` instance variables and values; then the `ISchedulerAlgorithm` interface (really a superclass) will implement `get_name()` and `get_description()` methods that return those instance values about the algorithm

* A03: to support R04, a `sched_algo_scorer.AlgoScorer` class will provide methods to receive the inputs to, and outputs (the generated schedule) from, the scheduler algorithm and will generate the numerical score to reflect the fit of the generated schedule (and thus the scheduler algorithm).

* A04: for R01, our implementation will make use of Python classes including an 
`ISchedulerAlgorithm` interface using the `ABCMeta` Python module, which standardizes (and requires implementation of) a set of public methods with which clients can interact with algorithms.


<br>
<br>

## Installation

To install for local running (for testing), perform the following steps

1. Create a virtualenv:

		$ python3 -m venv .venv

		$ source .venv/bin/activate

2. install the dependencies:

		$ python3 -m pip install -r requirements.txt

## Running at the commandline:

	$ ./test_scheduler_plugins_loading.py



## Scoring Scheduler Algorithms 
### How to Score Scheduler Algorithm Effectiveness
We now have two different types of Scheduler Algorithms (SAs) based on two different frameworks:

* [Google's OR Tools](https://developers.google.com/optimization) (OR = Operations Research)

* [PuLP](https://coin-or.github.io/pulp/)  (LP = Linear Programming)

These are the initially-selected frameworks for generating schedules.  However, we anticipate further evolution of SAs over time as we expand the constraints, and better understand the optimal needs to be addressed.  To know whether the evolved versions of SAs are improvements or degradations in effectiveness,
we need a method to score the effectiveness of our Scheduler Algoriths.  There is an effort
to create a python class and script that uses that class to read the input constraints and to read the output schedules and then computes an overall numerical score that reflects the effectivness of the algorithm that produced it.

The criteria used to compute the score, in no particular order, include:

1. whether the number of weeks constraint was satisfied; i.e. schedule produced for the set of weeks

1. whether there are schedule entries for the targeted shifts

1. whether all the activity / task types are present in the schedule

1. whether all agents where included in the output schedule, even if scheduled "off"

1. extra score points if the SA satisfied any special requests constraints (e.g. avoiding/preferring certain days of the week)

1. whether each agent was given time off between consecutive shifts

1. serious penalty for failure to provide agents for a day or more during the work week (except weekends)

1. across the set of agents:

	1. the average number of meal breaks is close to 1

	1. the average number of regular breaks per shift is close to 2

1. whether meal and regular breaks were at the start and end of shift  (if so penalize score)

1. whether on-shift agents were allocated the required 2 regular breaks and 1 meal break per shift

1. whether the breaks were of appropriate length, based on the input constraints

1. whether the majority of agents' shift time was spent on-queue

1. that the non-queue time of any on-shift agent includes a training activity

1. ? some score addition based on lines of code (shorter is better)

### Some goals for the Scoring capability:

1. the implementation will be of benefit as part of WFM as we expect future versions of algorithms, and the logging and even the possible reporting of effectiveness to user will be of benefit; therefore it should be implemented in a way that can be easily run against future algorithms

1. since the set of constraints can change over time, the feeding of the input constraints data to the scoring shold be flexible and not hard-coded

1. the scoring result should be accessible programmatically rather than as stdout only


## Open Questions
1. What is WFM trying to use as its objective?
	1. A: minimize total agents scheduled while ensuring that coverage of calls
1. Given the Python module dependencies that each algorithm has, how best to make these available during deployment?
1. Do we care about the processing time to provide the schedule?
1. What AWS compute service is best for implementing the Scheduler Service?
1. 4. How should we document the expected format of the input constraints
1. How should we document the expected format of the output schedule
