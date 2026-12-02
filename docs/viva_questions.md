# Viva Questions and Answers

**1. What problem does this project solve?**  
It finds which station limits the output of a serial production line, quantifies the loss and tests improvements, using simulated Industry 4.0 data.

**2. Why is the data simulated?**  
No physical IoT hardware is required. The simulator produces the same record structure real telemetry would, so the analytics can later be fed by real data. All screens are labelled as simulated.

**3. What is a bottleneck?**  
The station with the lowest effective capacity in a serial flow; it sets the maximum throughput of the whole line (Theory of Constraints).

**4. Why not pick the machine with the lowest production count?**  
Stations downstream of the constraint are starved and produce less although they are healthy. The detector combines capacity, load, queues, downstream starvation and downtime.

**5. List the signals in the bottleneck score.**  
Constraint (0.35), load (0.20), queue (0.20), downstream starvation (0.15), downtime (0.10), multiplied by (1 - blocked share).

**6. What is effective capacity?**  
3600 / average actual cycle time × availability, in units per hour. It includes the capacity lost to downtime.

**7. What do queues tell us?**  
Work accumulating in front of a station means it cannot keep up with its supplier - a classic bottleneck symptom.

**8. What do starved and blocked mean?**  
Starved: waiting for input (upstream is slower). Blocked: finished unit cannot move on because the next buffer is full (downstream is slower).

**9. Why is a blocked station penalised in the score?**  
Blocking shows the constraint is further downstream, so the station cannot be the bottleneck.

**10. How is OEE defined?**  
OEE = Availability × Performance × Quality.

**11. How is Availability computed?**  
(Planned time - downtime) / planned time.

**12. How is Performance computed?**  
Ideal cycle time × units processed / operating time, capped at 1. Idle and slow cycles reduce it.

**13. How is Quality computed?**  
Good units / total units processed.

**14. Why do non-bottleneck stations have low OEE here?**  
Starved time counts as performance loss; this correctly shows they are limited by upstream flow, not by themselves.

**15. What does the system do with zero denominators?**  
Safe division returns 0 (e.g. no units gives Quality 0); zero downtime gives Availability 1. Tests cover these cases.

**16. How does the simulator guarantee sequential flow?**  
Each station pulls from the buffer filled by the previous one; units cannot be created mid-line. Tests verify unit conservation across buffers.

**17. Which random elements are included?**  
Log-normal cycle times, Bernoulli defects, exponential time between failures, gamma repair times.

**18. What is a tick?**  
One simulation step, 60 simulated seconds by default.

**19. How are breakdowns modelled?**  
Per tick hazard 1 - exp(-tick/MTBF) scaled by how busy the machine was; repair time is gamma distributed with mean MTTR.

**20. What does preventive maintenance do in the model?**  
Adds planned stops after N busy minutes and halves the breakdown hazard (a documented assumption).

**21. Why SQLite?**  
Serverless, built into Python, offline and sufficient for time-series records of one factory simulation.

**22. How are SQL injection risks avoided?**  
Only parameterised queries are used; a test stores a malicious string as data.

**23. Does restarting the app delete data?**  
No. Tables are created with IF NOT EXISTS. Only the confirmed reset (type RESET) clears the database.

**24. What is a run?**  
One simulation experiment (demo, live, ...) stored with seed, tick length, start time and machine configuration.

**25. How does the dashboard get its numbers?**  
From SQLite records via Pandas; nothing is hardcoded.

**26. How does the optimisation engine work?**  
Rule-based thresholds on measured KPIs generate recommendations, some with concrete parameter changes.

**27. How is the before/after comparison produced?**  
Baseline and modified configurations are simulated with identical seeds over several replications and averaged.

**28. Are the optimisation savings real?**  
No. They are simulated estimates, labelled as such; they are not measured industrial savings.

**29. Why use replications?**  
Randomness makes single runs noisy; averaging several seeds gives more stable comparisons.

**30. Can the bottleneck move after an improvement?**  
Yes. Once the constraint is faster than the next station, the bottleneck shifts; the simulator reports the new one.

**31. What is estimated production loss?**  
Units lost because the bottleneck was down (downtime seconds / cycle time). Headroom shows the extra capacity available until the next constraint.

**32. What is the confidence level?**  
The score gap between the top two stations: >0.10 high, >0.03 medium, otherwise low.

**33. What are the limitations of the detector?**  
Heuristic weights, single product, no shifts or changeovers; not validated on real plants.

**34. How was the software tested?**  
pytest: simulator, database, analytics, OEE, bottleneck, optimisation and Streamlit page smoke tests (72 tests).

**35. How would real machine data be integrated?**  
Replace the simulator with an ingestion adapter (e.g. OPC UA/MQTT) that writes the same record fields to SQLite; analytics stay unchanged.

**36. Why Plotly and Streamlit?**  
Streamlit gives rapid interactive Python dashboards; Plotly provides interactive charts, both run offline.

**37. How does Industry 4.0 relate to this project?**  
It covers data collection, condition monitoring, KPI analytics, digital-twin style what-if simulation and maintenance planning.

**38. What is the Theory of Constraints?**  
Improving anything but the constraint does not raise system throughput; focus on identifying and elevating the constraint, then repeat.

