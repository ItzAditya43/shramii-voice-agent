-- PostgreSQL DDL generated from voice_agent/db/models.py (python -m voice_agent.run --show-db)

CREATE TABLE customers (
	id VARCHAR(8) NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	phone VARCHAR(20) NOT NULL, 
	language VARCHAR(10) DEFAULT 'en' NOT NULL, 
	address TEXT, 
	do_not_call BOOLEAN DEFAULT false NOT NULL, 
	opted_out_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (phone)
);

CREATE TABLE slots (
	id VARCHAR(4) NOT NULL, 
	start_time TIME WITHOUT TIME ZONE NOT NULL, 
	end_time TIME WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT slot_time_order CHECK (start_time < end_time)
);

CREATE TABLE technicians (
	id VARCHAR(8) NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	skills JSON NOT NULL, 
	shift_slots JSON NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE visits (
	id VARCHAR(8) NOT NULL, 
	customer_id VARCHAR(8) NOT NULL, 
	visit_date DATE NOT NULL, 
	appliance VARCHAR(30) NOT NULL, 
	issue TEXT, 
	booked_slot_id VARCHAR(4) NOT NULL, 
	booked_technician_id VARCHAR(8) NOT NULL, 
	status VARCHAR(24) DEFAULT 'booked' NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT uq_booking_tech_slot UNIQUE (visit_date, booked_technician_id, booked_slot_id), 
	FOREIGN KEY(customer_id) REFERENCES customers (id), 
	FOREIGN KEY(booked_slot_id) REFERENCES slots (id), 
	FOREIGN KEY(booked_technician_id) REFERENCES technicians (id)
);

CREATE TABLE waiting_list (
	id VARCHAR(8) NOT NULL, 
	customer_id VARCHAR(8) NOT NULL, 
	visit_date DATE NOT NULL, 
	appliance VARCHAR(30) NOT NULL, 
	issue TEXT, 
	preferred_window VARCHAR(12) DEFAULT 'any' NOT NULL, 
	added_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	status VARCHAR(16) DEFAULT 'waiting' NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(customer_id) REFERENCES customers (id)
);

CREATE TABLE call_responses (
	id SERIAL NOT NULL, 
	run_id VARCHAR(40) NOT NULL, 
	visit_id VARCHAR(8) NOT NULL, 
	customer_id VARCHAR(8) NOT NULL, 
	attempt INTEGER NOT NULL, 
	input_type VARCHAR(10) NOT NULL, 
	raw_input TEXT, 
	outcome VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT uq_call_attempt UNIQUE (run_id, visit_id, attempt), 
	FOREIGN KEY(visit_id) REFERENCES visits (id), 
	FOREIGN KEY(customer_id) REFERENCES customers (id)
);

CREATE TABLE schedule (
	id SERIAL NOT NULL, 
	schedule_date DATE NOT NULL, 
	technician_id VARCHAR(8) NOT NULL, 
	slot_id VARCHAR(4) NOT NULL, 
	visit_id VARCHAR(8), 
	waitlist_id VARCHAR(8), 
	status VARCHAR(16) NOT NULL, 
	needs_human BOOLEAN DEFAULT false NOT NULL, 
	reason TEXT NOT NULL, 
	run_id VARCHAR(40), 
	PRIMARY KEY (id), 
	CONSTRAINT uq_schedule_tech_slot UNIQUE (schedule_date, technician_id, slot_id), 
	CONSTRAINT uq_schedule_visit UNIQUE (schedule_date, visit_id), 
	CONSTRAINT uq_schedule_waitlist UNIQUE (schedule_date, waitlist_id), 
	CONSTRAINT one_job_source CHECK ((visit_id IS NULL) <> (waitlist_id IS NULL)), 
	FOREIGN KEY(technician_id) REFERENCES technicians (id), 
	FOREIGN KEY(slot_id) REFERENCES slots (id), 
	FOREIGN KEY(visit_id) REFERENCES visits (id), 
	FOREIGN KEY(waitlist_id) REFERENCES waiting_list (id)
);
