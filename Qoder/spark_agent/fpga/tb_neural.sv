`timescale 1ns/1ps
// Simulation top: tb_neural.sv + neural_core.v + hh_latency.v (SystemVerilog).
module tb_neural;
    reg clk = 0, rst = 1, save = 0, restore = 0, freeze = 0, cut_return = 0;
    reg [4:0] phase = 0;
    reg [2:0] sense = 0;
    reg feedback = 0;
    wire [1:0] action;
    wire [7:0] prediction;
    wire [23:0] motor_times;
    wire [15:0] read_times, weight_sum;
    wire [2:0] observed;
    wire outcome;

    neural_core dut(
        .clk(clk), .rst(rst), .phase(phase), .save(save), .restore(restore),
        .freeze(freeze), .cut_return(cut_return), .sense(sense), .feedback(feedback),
        .action(action), .prediction(prediction), .motor_times(motor_times),
        .read_times(read_times), .weight_sum(weight_sum), .observed(observed), .outcome(outcome)
    );

    always #5 clk = ~clk;
    integer trials = 0;
    initial begin
        #1000000;
        $fatal(1, "timeout: trial=%0d phase=%0d", trials, phase);
    end

    // Read-only views. Never use the DUT's shadow copies as the reference.
    wire [647:0] weights;
    genvar g;
    generate for (g=0; g<54; g=g+1) begin : monitor_w
        assign weights[12*g +: 12] = dut.w[g];
    end endgenerate
    wire [8:0] biases = {dut.bias[2], dut.bias[1], dut.bias[0]};
    wire [23:0] traces = {dut.trace[2], dut.trace[1], dut.trace[0]};
    wire [11:0] ages = {dut.age[2], dut.age[1], dut.age[0]};
    wire [26:0] loads = {dut.fatigue[2], dut.fatigue[1], dut.fatigue[0]};
    wire [40:0] motion = {dut.pointer, ages, loads};
    typedef logic [737:0] state_t;  // 648 + 9 + 24 + 41 + 16
    wire [737:0] persistent_state = {weights, biases, traces, motion, weight_sum};
    wire [53:0] report = {motor_times, action, observed, read_times, prediction, outcome};
    state_t checkpoint;

    // Inputs change on falling edges; observe only after all rising-edge NBAs settle.
    task automatic tick(input [4:0] p);
        integer i, total;
        begin
            phase = p;
            @(posedge clk);
            @(negedge clk);
            if (^{persistent_state, report} === 1'bx)
                $fatal(1, "X/Z: trial=%0d phase=%0d", trials, p);
            total = 0;
            for (i=0; i<54; i=i+1)
                total = total + {1'b0, dut.w[i]} - 2048;
            if (weight_sum !== total[15:0])
                $fatal(1, "sum: trial=%0d phase=%0d expected=%h got=%h", trials,p,total[15:0],weight_sum);
        end
    endtask

    task automatic reset_core;
        begin
            rst = 1;
            freeze = 0; cut_return = 0; feedback = 0; sense = 0;
            tick(0);
            rst = 0;
            if (persistent_state !== {{54{12'd2048}}, {3{3'd3}}, 24'd0, 41'd0, 16'd0} ||
                report !== {24'd0,2'd0,3'd0,16'd0,8'd128,1'b0})
                $fatal(1, "incorrect reset state");
        end
    endtask

    // Separate boundary cycles, as in agent_pair; no phase-17 write overlaps them.
    task automatic boundary(input bit saving);
        begin
            if (saving) checkpoint = persistent_state;
            save = saving; restore = !saving;
            tick(saving ? 5'd18 : 5'd19);
            save = 0; restore = 0;
            if (persistent_state !== checkpoint)
                $fatal(1, "boundary mismatch: save=%b trial=%0d xor=%h", saving,trials,persistent_state^checkpoint);
        end
    endtask

    // Independently decode A, B, C, AB, AC, BC. No dependency on live/eligible/new_w.
    function automatic [53:0] local_mask(input [1:0] site, input [2:0] s);
        integer base;
        begin
            base = 18*site;
            local_mask = 0;
            local_mask[base + s[2]] = 1;
            local_mask[base + 2 + s[1]] = 1;
            local_mask[base + 4 + s[0]] = 1;
            local_mask[base + 6 + s[2:1]] = 1;
            local_mask[base + 10 + {s[2],s[0]}] = 1;
            local_mask[base + 14 + s[1:0]] = 1;
        end
    endfunction

    // Bit p is the feedback driven at phase p. These two waveforms also put
    // the wrong answer on the bus at commit, on opposite sides of the sample.
    localparam [17:0] POS = 18'h10000, NEG = 18'h2ffff;
    task automatic trial(input [2:0] s, input [17:0] fb, input bit frozen, input bit cut);
        integer p, i, err, change, ideal, winner, idx, best, ratio, positive, t_dark, t_light;
        state_t start_state;
        reg [647:0] old_weights;
        reg [8:0] old_bias;
        reg [23:0] old_trace;
        reg [2:0] expected_sense;
        reg expected_outcome;
        reg [1:0] chosen;
        reg [7:0] locked;
        reg [53:0] mask;
        reg [11:0] prior_w, actual_w;
        begin
            trials = trials + 1;
            start_state = persistent_state;
            old_weights = weights; old_bias = biases; old_trace = traces;
            expected_sense = observed; expected_outcome = outcome;
            freeze = frozen; cut_return = cut;
            for (p=0; p<=17; p=p+1) begin
                sense = (p<=3) ? s : ~s;
                feedback = fb[p];
                tick(p[4:0]);
                if (p==3) expected_sense = s;
                if (p==16) expected_outcome = fb[16];
                if (observed !== expected_sense || outcome !== expected_outcome)
                    $fatal(1, "sample timing: trial=%0d phase=%0d sense=%b outcome=%b", trials,p,observed,outcome);
                if (p<17 && persistent_state !== start_state)
                    $fatal(1, "early state change: trial=%0d phase=%0d", trials,p);
                if (p==2) begin
                    best=241; winner=-1;
                    for(i=0; i<3; i=i+1) begin
                        idx=(dut.pointer+i)%3;
                        if(motor_times[8*idx +: 8] < best) begin
                            winner=idx; best=motor_times[8*idx +: 8];
                        end
                    end
                    if(winner<0 || action!==winner[1:0]) $fatal(1,"wrong motor race");
                    chosen=winner[1:0];
                end
                if (p>=2 && (action>2 || action !== chosen))
                    $fatal(1, "invalid or unlocked action: trial=%0d phase=%0d", trials,p);
                if (p==14) begin
                    t_dark=read_times[7:0]; t_light=read_times[15:8];
                    if(t_dark<21 || t_dark>170 || t_light<21 || t_light>170) $fatal(1,"read bounds");
                    ratio=32*((t_dark>t_light)?t_dark-t_light:t_light-t_dark)/(t_dark+t_light);
                    positive=ratio<2?140:ratio<4?162:ratio<6?183:ratio<9?205:ratio<13?226:
                             ratio<18?242:ratio<24?250:253;
                    locked=(t_dark==t_light)?128:((t_dark>t_light)?positive:255-positive);
                    if(locked!==prediction) $fatal(1,"readout mapping");
                end
                if (p>14 && prediction !== locked)
                    $fatal(1, "prediction changed after lock: trial=%0d phase=%0d", trials,p);
            end
            mask = local_mask(chosen, s);
            for (i=0; i<54; i=i+1) begin
                prior_w = old_weights[12*i +: 12];
                actual_w = dut.w[i];
                err=fb[16] ? 255-locked : locked;
                case ((i%18)/2)
                    0: change=err+err/2+err/8;
                    1: change=err+err/2+err/4;
                    2: change=2*err;
                    default: change=2*err+err/2+err/8+err/16;
                endcase
                ideal=prior_w;
                if(!frozen && mask[i]) ideal=fb[16]?ideal+change:ideal-change;
                if(ideal>4095) ideal=4095;
                if(ideal<0) ideal=0;
                if(actual_w!==ideal[11:0]) $fatal(1,"weight %0d got %0d expected %0d",i,actual_w,ideal);
            end
            if (frozen && biases !== old_bias) $fatal(1, "freeze changed bias");
            for (i=0; i<3; i=i+1)
                if ((cut || i!=chosen) && dut.trace[i] !== ((old_trace[8*i +: 8]*3)>>2))
                    $fatal(1, "trace should only decay: trial=%0d site=%0d", trials,i);
            freeze = 0; cut_return = 0;
        end
    endtask

    state_t positive_state;
    reg [53:0] positive_report;
    reg [647:0] learned_w;
    reg [8:0] learned_bias;
    reg [23:0] learned_trace;
    reg [40:0] learned_motion;
    state_t replay_state [0:3];
    reg [53:0] replay_report [0:3];
    integer n;
    reg saturated;
    initial begin
        reset_core();
        trial(3'b101, POS, 0, 0);
        positive_state = persistent_state; positive_report = report;
        learned_w = weights; learned_bias = biases; learned_trace = traces; learned_motion = motion;
        if (learned_trace==0 || learned_bias=={3{3'd3}} || weight_sum==0)
            $fatal(1, "inactive learning/return control");

        // Identical initial history. Vary sense and feedback independently.
        for (n=0; n<16; n=n+1) begin
            reset_core();
            trial(n[2:0], n[3] ? POS : NEG, 0, 0);
            if ({motor_times,action} !== positive_report[53:28])
                $fatal(1, "pre-sense decision depends on current input: case=%0d", n);
            if (n[2:0]==3'b101 && report[53:1] !== positive_report[53:1])
                $fatal(1, "feedback leaked into locked prediction/readout");
        end
        reset_core();
        trial(3'b101, 18'h3ffff, 0, 0); // same bit 16, invert every other bit
        if (persistent_state !== positive_state || report !== positive_report)
            $fatal(1, "feedback outside phase 16 affected the trial");

        reset_core();
        trial(3'b101, POS, 1, 0);
        if (weight_sum!=0 || motion!==learned_motion || traces!==learned_trace || report!==positive_report)
            $fatal(1, "freeze must block plasticity, not motor dynamics or return");
        reset_core();
        trial(3'b101, POS, 0, 1);
        if (traces!=0 || weights!==learned_w || biases!==learned_bias || motion!==learned_motion || report!==positive_report)
            $fatal(1, "cut_return must suppress the trace increment only");

        // Non-reset checkpoint. Record the unmodified branch, then intervene
        // from that same boundary and finally replay the entire branch.
        reset_core();
        repeat (4) trial(3'b101, POS, 0, 0);
        boundary(1);
        for (n=0; n<4; n=n+1) begin
            trial(3'b010 ^ n[2:0], n[0] ? NEG : POS, 0, 0);
            replay_state[n] = persistent_state;
            replay_report[n] = report;
        end
        boundary(0);
        trial(3'b010, NEG, 0, 0);
        if (report[53:1] !== replay_report[0][53:1] || persistent_state === replay_state[0])
            $fatal(1, "feedback intervention changed prediction or failed to change state");
        trial(3'b111, POS, 0, 1); // exercise decay with nonzero prior traces
        boundary(0);
        for (n=0; n<4; n=n+1) begin
            trial(3'b010 ^ n[2:0], n[0] ? NEG : POS, 0, 0);
            if (report !== replay_report[n] || persistent_state !== replay_state[n])
                $fatal(1, "replay mismatch at step %0d", n);
        end

        // Exercise modular underflow, then clipping: nominal gains no longer
        // equal actual deltas at a rail. The independent sum runs on every tick.
        reset_core();
        trial(3'b000, NEG, 0, 0);
        if (!weight_sum[15]) $fatal(1, "negative sum did not wrap");
        reset_core();
        repeat (1200) trial(3'b111, POS, 0, 1);
        saturated = 0;
        for (n=0; n<54; n=n+1)
            if (dut.w[n]==4095) saturated = 1;
        if (!saturated) $fatal(1, "saturation not exercised");
        $display("PASS tb_neural: %0d trials, timing/locality/checksum/freeze/cut/restore/replay", trials);
        $finish;
    end
endmodule
