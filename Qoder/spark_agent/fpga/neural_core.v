// Clocked hardware only. Index 0 is the lowest byte of motor_times / read_times.
// No simulation clock, training trace, host memory, tick number or target law in this module.
// The fixed-point learner approximates the original real-valued gains and sigmoid.
// Phase protocol shared with agent_pair: 0..2 decide, 3..7 sense and align,
// 8..12 integrate, 13..15 predict, 16 observe feedback, 17 commit & report.
module neural_core(
    input wire clk, input wire rst, input wire [4:0] phase,
    input wire save, input wire restore, input wire freeze, input wire cut_return,
    input wire [2:0] sense, input wire feedback,
    output reg [1:0] action, output reg [7:0] prediction,
    output reg [23:0] motor_times, output reg [15:0] read_times,
    output wire [15:0] weight_sum, output reg [2:0] observed, output reg outcome
);
    // Three independent action cells. The only persistent inputs to an action are
    // refractory load, waiting, past prediction error and the tie-break pointer.
    reg [3:0] age [0:2], age_copy [0:2];
    reg [8:0] fatigue [0:2], fatigue_copy [0:2];
    reg [7:0] trace [0:2], trace_copy [0:2];
    reg [2:0] bias [0:2], bias_copy [0:2]; // 0..6 represents -3..3; common to both readouts
    reg [1:0] pointer, pointer_copy;
    reg [5:0] drive [0:2];
    wire [7:0] tm [0:2];
    wire [8:0] cooled [0:2];
    wire [7:0] faded [0:2];
    genvar j;
    generate for (j=0;j<3;j=j+1) begin: motor
        wire [9:0] excitation = 10'd168 + {1'b0,age[j],5'b0} + {2'b0,trace[j]};
        wire [9:0] net_drive = excitation < {1'b0,fatigue[j]} ? 10'd0 : excitation - {1'b0,fatigue[j]};
        wire [11:0] decay = {fatigue[j],3'b0} - {3'b0,fatigue[j]} + 12'd4;
        wire [9:0] leak = {trace[j],2'b0} - {2'b0,trace[j]};
        assign cooled[j] = decay[11:3];
        assign faded[j] = leak[9:2];
        always @(posedge clk) if (phase==0)
            drive[j] <= net_drive < 64 ? 6'd4 : (net_drive >= 640 ? 6'd40 : net_drive[9:4]);
        hh_latency motor_cell(.drive(drive[j]),.latency(tm[j]));
    end endgenerate
    wire [7:0] t0=motor_times[7:0], t1=motor_times[15:8], t2=motor_times[23:16];
    wire first0=(t0<=t1)&&(t0<=t2);
    wire first1=(t1<=t0)&&(t1<=t2);
    wire first2=(t2<=t0)&&(t2<=t1);

    // One-hot A/B/C events are emitted at offsets 0,2,4. Delays 4,2,0
    // align the inputs of the three nonlinear coincidence banks at offset 4.
    reg [7:0] delay_a;
    reg [3:0] delay_b;
    wire [1:0] a=delay_a[7:6], b=delay_b[3:2], c=observed[0]?2'b10:2'b01;
    wire [3:0] ab={{2{a[1]}}&b,{2{a[0]}}&b};
    wire [3:0] ac={{2{a[1]}}&c,{2{a[0]}}&c};
    wire [3:0] bc={{2{b[1]}}&c,{2{b[0]}}&c};
    reg [17:0] live;
    // Six groups of 3 direct pairs + 3 four-way coincidence banks per site.
    // W is stored in offset binary; code 2048 is zero, 0..4095 is -2048..2047.
    reg [11:0] w [0:53], w_copy [0:53];
    wire [53:0] eligible={{18{action==2}}&live,{18{action==1}}&live,{18{action==0}}&live};
    wire [11:0] active [0:17];
    genvar f;
    generate for(f=0;f<18;f=f+1) begin: read_feature
        assign active[f] = ({12{eligible[f]}}&w[f]) | ({12{eligible[f+18]}}&w[f+18]) |
                           ({12{eligible[f+36]}}&w[f+36]);
    end endgenerate
    reg [11:0] term [0:5];
    reg [12:0] pair_sum [0:2];
    reg [14:0] total;
    reg [5:0] dark_i,light_i;
    wire [7:0] dark_t,light_t;
    hh_latency read0(.drive(dark_i),.latency(dark_t));
    hh_latency read1(.drive(light_i),.latency(light_t));
    function [5:0] limit_input;
        input reg [7:0] biased; // current offset by 64; explicit function variable for PDS
        begin limit_input = biased<66 ? 6'd2 : (biased>90 ? 6'd26 : biased[5:0]); end
    endfunction
    wire [7:0] center=8'd81-{5'd0,bias[action]};
    wire [7:0] evidence={1'b0,total[14:8]}; // zero weight -> 48
    // Piecewise sigmoid of the normalized latency difference. No side input from the environment.
    wire [7:0] dark=read_times[7:0], light=read_times[15:8];
    wire [8:0] both={1'b0,dark}+{1'b0,light};
    wire [7:0] gap=dark>light?dark-light:light-dark;
    wire [13:0] scaled_gap={1'b0,gap,5'd0};
    wire [13:0] scale={5'b0,both};
    reg [7:0] high;
    always @* begin
        if      (scaled_gap>=scale*24) high=8'd253;
        else if (scaled_gap>=scale*18) high=8'd250;
        else if (scaled_gap>=scale*13) high=8'd242;
        else if (scaled_gap>=scale*9)  high=8'd226;
        else if (scaled_gap>=scale*6)  high=8'd205;
        else if (scaled_gap>=scale*4)  high=8'd183;
        else if (scaled_gap>=scale*2)  high=8'd162;
        else if (gap!=0)              high=8'd140;
        else                          high=8'd128;
    end
    // Only the selected site and active dendrites receive the signed error.
    wire [7:0] error=outcome?(8'd255-prediction):prediction;
    wire [11:0] e={4'b0,error};
    wire [11:0] ga=e+(e>>1)+(e>>3), gb=e+(e>>1)+(e>>2), gc=e<<1;
    wire [11:0] gp=(e<<1)+(e>>1)+(e>>3)+(e>>4);
    wire [8:0] bump=error>122?{1'b0,error-8'd122}:9'd0;
    wire [9:0] reward={2'b0,faded[action]}+(cut_return?10'b0:(({1'b0,bump}*11)>>4));
    function [11:0] adjust;
        input reg [11:0] old_w;
        input reg [11:0] change;
        input reg up;
        reg [12:0] added;
        begin
            added={1'b0,old_w}+{1'b0,change};
            if (up) adjust=added[12]?12'd4095:added[11:0];
            else adjust=change>old_w?12'd0:old_w-change;
        end
    endfunction
    // Commit and snapshot have disjoint cycles. Pausing inside a trial is not a checkpoint.
    genvar k;
    wire [11:0] new_w [0:53];
    generate for(k=0;k<54;k=k+1) begin: plastic
        wire [11:0] lr=(k%18<2)?ga:((k%18<4)?gb:((k%18<6)?gc:gp));
        assign new_w[k]=adjust(w[k],lr,outcome);
        always @(posedge clk) begin
            if (rst) begin w[k]<=12'd2048; w_copy[k]<=12'd2048; end
            else if (restore) w[k]<=w_copy[k];
            else if (save) w_copy[k]<=w[k];
            else if (phase==17 && eligible[k] && !freeze) w[k]<=new_w[k];
        end
    end endgenerate
    // Checksum is derived from the 54 actual weights, modulo 65536; not a learning input.
    // A balanced tree avoids a 54-adder serial carry path. 54 * 2048 mod 65536 = 45056.
    wire [15:0] level1 [0:26],level2 [0:13],level3 [0:6],level4 [0:3],level5 [0:1];
    genvar g1,g2,g3,g4,g5;
    generate
        for(g1=0;g1<27;g1=g1+1) begin: add1
            assign level1[g1]={4'd0,w[g1*2]}+{4'd0,w[g1*2+1]};
        end
        for(g2=0;g2<13;g2=g2+1) begin: add2
            assign level2[g2]=level1[g2*2]+level1[g2*2+1];
        end
        for(g3=0;g3<7;g3=g3+1) begin: add3
            assign level3[g3]=level2[g3*2]+level2[g3*2+1];
        end
        for(g4=0;g4<3;g4=g4+1) begin: add4
            assign level4[g4]=level3[g4*2]+level3[g4*2+1];
        end
        for(g5=0;g5<2;g5=g5+1) begin: add5
            assign level5[g5]=level4[g5*2]+level4[g5*2+1];
        end
    endgenerate
    assign level2[13]=level1[26];
    assign level4[3]=level3[6];
    assign weight_sum=level5[0]+level5[1]-16'd45056;
    integer u;
    always @(posedge clk) begin
        if (rst) begin
            pointer<=0; pointer_copy<=0;
            for(u=0;u<3;u=u+1) begin
                age[u]<=0; fatigue[u]<=0; trace[u]<=0; bias[u]<=3;
                age_copy[u]<=0; fatigue_copy[u]<=0; trace_copy[u]<=0; bias_copy[u]<=3;
            end
        end else if (restore) begin
            pointer<=pointer_copy;
            for(u=0;u<3;u=u+1) begin
                age[u]<=age_copy[u]; fatigue[u]<=fatigue_copy[u]; trace[u]<=trace_copy[u]; bias[u]<=bias_copy[u];
            end
        end else if (save) begin
            pointer_copy<=pointer;
            for(u=0;u<3;u=u+1) begin
                age_copy[u]<=age[u]; fatigue_copy[u]<=fatigue[u]; trace_copy[u]<=trace[u]; bias_copy[u]<=bias[u];
            end
        end else if (phase==17) begin
            pointer<=action==2?0:action+1'b1;
            for(u=0;u<3;u=u+1) begin
                if(action==u) begin
                    age[u]<=0; fatigue[u]<=cooled[u]+9'd48; trace[u]<=reward>192?8'd192:reward[7:0];
                    if(!freeze) begin
                        if((dark<29 || light<29) && bias[u]<6) bias[u]<=bias[u]+1'b1;
                        else if(dark>29 && light>29 && bias[u]>0) bias[u]<=bias[u]-1'b1;
                    end
                end else begin
                    age[u]<=age[u]==9?4'd9:age[u]+1'b1;
                    fatigue[u]<=cooled[u]; trace[u]<=faded[u];
                end
            end
        end
    end
    // The trial scratch registers are all overwritten before use after restore.
    always @(posedge clk) begin
        if (rst) begin
            action<=0; prediction<=128; observed<=0; outcome<=0; live<=0;
            motor_times<=0; read_times<=0; delay_a<=0; delay_b<=0;
        end else if (!save && !restore) case(phase)
            1: motor_times<={tm[2],tm[1],tm[0]};
            2: case(pointer)
                1: action<=first1?1:(first2?2:0);
                2: action<=first2?2:(first0?0:1);
                default: action<=first0?0:(first1?1:2);
            endcase
            3: begin observed<=sense; delay_a<={6'd0,sense[2]?2'b10:2'b01}; delay_b<=0; end
            4: delay_a<=delay_a<<2;
            5: begin delay_a<=delay_a<<2; delay_b<={2'd0,observed[1]?2'b10:2'b01}; end
            6: begin delay_a<=delay_a<<2; delay_b<=delay_b<<2; end
            7: live<={bc,ac,ab,c,b,a};
            8: begin
                term[0]<=active[0]|active[1]; term[1]<=active[2]|active[3]; term[2]<=active[4]|active[5];
                term[3]<=active[6]|active[7]|active[8]|active[9];
                term[4]<=active[10]|active[11]|active[12]|active[13];
                term[5]<=active[14]|active[15]|active[16]|active[17];
            end
            9: begin
                pair_sum[0]<={1'b0,term[0]}+{1'b0,term[1]}; pair_sum[1]<={1'b0,term[2]}+{1'b0,term[3]};
                pair_sum[2]<={1'b0,term[4]}+{1'b0,term[5]};
            end
            10: total<={2'b0,pair_sum[0]}+{2'b0,pair_sum[1]}+{2'b0,pair_sum[2]}+15'd128;
            11: begin dark_i<=limit_input(center+48-evidence); light_i<=limit_input(center+evidence-48); end
            12: read_times<={light_t,dark_t};
            14: prediction<=dark>=light?high:8'd255-high;
            16: outcome<=feedback;
            default: ;
        endcase
    end
endmodule
