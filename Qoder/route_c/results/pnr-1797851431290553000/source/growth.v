`timescale 1ns/1ps
`default_nettype none
// 16 anonymous sensory bits; up to 32 recruited recurrent cells. No class or partition file.
// Entry [4:0] transient and [9:5] consolidated signed two's complement weights.
// Signs belong to synapses; this is not a Dale-constrained or biophysical network.
module growth #(parameter integer PERIOD=50000, AGE_PERIOD=1500000000)(input wire clk,rst,start,input wire [7:0] op,input wire [87:0] packet,output reg done,output reg [127:0] result,output wire available);
 localparam IDLE=0,CLEAR=1,FIND=2,CHOOSE=3,ADD=4,SCAN=5,WAIT_C=6,COMMIT=7,LEARN=8,REPORT=9,AGING=10,READ=11,SUM=12,FIRE=13,LATCH=14,PAUSE=15,FINAL=16;
 reg [4:0] state;
 reg [15:0] proto[0:31];reg [15:0] uses[0:31];reg [31:0] inhibited;
 // Evidence retained on the device: recruitment cause, last synapse update, and propagation parent.
 reg [15:0] born_obs[0:31];reg [4:0] birth_distance[0:31];reg [4:0] birth_parent[0:31];
 reg [31:0] birth_meta[0:31];reg [31:0] birth_stimulus[0:31];reg [7:0] birth_reason[0:31];reg [13:0] birth_conflict[0:31];
 reg [15:0] propagation_count[0:31];reg [7:0] last_wave[0:31];reg [31:0] last_parent_mask[0:31];reg [31:0] last_prop_stimulus[0:31];
 reg [9:0] mem[0:1023];reg [15:0] synapse_obs[0:1023];reg [7:0] synapse_reason[0:1023];reg [31:0] synapse_meta[0:1023];reg [9:0] addr;
 reg [5:0] live,entries;reg [15:0] observations,pruned,cycles,conflicts;
 reg [4:0] previous,winner,best;reg was,novel,clash,split,overflow,tied;
 reg [5:0] index;reg [4:0] distance;
 reg [87:0] ev;reg [7:0] operation;
 wire [15:0] sense=ev[15:0];wire [7:0] obj=ev[23:16],group_id=ev[31:24],outcome=ev[39:32],epoch=ev[47:40];
 wire [31:0] event_meta={epoch,outcome,group_id,obj};
 wire begins=ev[48];wire teach=operation==18;wire learn=operation==16||teach;
 reg [30:0] age_clock;reg [15:0] waiting;reg [7:0] rounds;reg manual;
 reg [31:0] active,recent,older,next_active;reg [31:0] waves[0:7];reg [2:0] wave;
 reg autonomous;
 // Snapshot the eight propagation steps into a separate serial shift register.
 reg [255:0] history;
 wire [31:0] w0=history[31:0],w1=history[63:32],w2=history[95:64],w3=history[127:96];
 wire [31:0] w4=history[159:128],w5=history[191:160],w6=history[223:192],w7=history[255:224];
 always @(posedge clk)begin
  if(rst||state==CLEAR)history<=0;
  else if(state==LATCH&&!autonomous)history<={active,history[255:32]};
 end
 reg signed [11:0] total;
 reg [31:0] cut;reg ignore_negative;
 reg [7:0] latency[0:31];reg [31:0] winner_bit;
 reg [31:0] seen_contradiction;reg [9:0] witness;
 wire [4:0] src=addr[9:5],dst=addr[4:0];
 wire signed [4:0] transient_w=mem[addr][4:0];wire signed [4:0] stable_w=mem[addr][9:5];
 wire signed [6:0] fast={{2{transient_w[4]}},transient_w};wire signed [6:0] slow={{2{stable_w[4]}},stable_w};
 wire signed [6:0] eff=fast+slow;
 function [4:0] limit;
  input reg signed [6:0] a;
  begin if(a>15)limit=15;else if(a< -15)limit=5'b10001;else limit=a[4:0];end
 endfunction
 function [4:0] pop;
  input reg [15:0] v;
  integer i;begin pop=0;for(i=0;i<16;i=i+1)pop=pop+v[i];end
 endfunction
 wire [4:0] dist_now=pop(sense^proto[index[4:0]]);
 // Each 16 events, or every 30 s of wall clock, advance the same decay sweep.
 // A strong trace must survive a sweep to be consolidated. The two stores decay at different rates.
 wire signed [6:0] aged_fast=fast>0?fast-7'sd1:fast<0?fast+7'sd1:0;
 wire signed [6:0] aged_slow=(cycles[3:0]!=15)?slow:slow>0?slow-7'sd1:slow<0?slow+7'sd1:0;
 wire signed [6:0] moved=(fast>=7&&aged_slow<15)?7'sd1:(fast<= -7&&aged_slow> -15)? -7'sd1:0;
 wire signed [6:0] new_fast=aged_fast-moved;
 wire signed [6:0] new_slow=aged_slow+moved;
 // A wrong next cell depresses its old incoming prediction; reverse timing drives inhibition.
 reg signed [6:0] delta;
 always @* begin
  delta=0;
  if(src!=dst && src<live && dst<live && was && !begins && previous!=winner)begin
   if(src==previous&&dst==winner)delta=3;
   else if(src==winner&&dst==previous)delta= -2;
   else if(src==previous&&eff>0)delta= -1;
  end
  if(clash&&src==previous&&dst==best&&was&&!begins&&src!=dst)delta= -6;
 end
 // Separate scope for each learned sensory cluster. A class is the winning cell, not a host label.
 // The unmodified BLAB2 comparison unit gets the observed object, outcome and source IDs.
 wire counter_done;wire [127:0] scan_result;
 wire [7:0] cls={3'b0,winner}+1'b1;
 wire [87:0] row={outcome,8'd1,group_id,8'd1,epoch,8'd1,8'd1,cls,obj,cls,8'd1};
 wire [87:0] scope={24'b0,8'd1,epoch,32'b0,cls,8'd1};
 wire c_start=(state==ADD||state==SCAN||state==CLEAR&&addr==0);
 wire [7:0] cmd=(state==ADD)?8'd2:(state==SCAN)?8'd5:8'd1;
 counter detector(.clk(clk),.rst(rst),.start(c_start),.cmd(cmd),.packet(state==ADD?row:scope),.done(counter_done),.result(scan_result));
 assign available=state==IDLE;
 reg [31:0] free_steps,free_fires;
 reg [15:0] since_wave;
 reg [31:0] last_free;
 wire [31:0] target_bit=32'b1<<winner;
 // Recurrent HH firing. Algebraic sum includes real negative currents. Each wave reads a frozen frontier.
 wire [5:0] drive=total<=0?6'd8:total>=32?6'd40:6'd8+total[5:0];
 wire [7:0] firetime;
 hh_latency response(.drive(drive),.latency(firetime));
 wire can_fire=dst<live&&!active[dst]&&!recent[dst]&&!older[dst]&&!cut[dst]&&!inhibited[dst]&&firetime<=32;
 wire [31:0] next_mask=next_active|(can_fire?(32'b1<<dst):32'b0);
 wire [31:0] stimulus=operation==25 ? ev[31:0] : (winner_bit&~inhibited);
 reg [31:0] propagated;
 integer j;
 always @(posedge clk)begin
  done<=0;
  if(rst)begin state<=CLEAR;addr<=0;operation<=0;result<=0;age_clock<=0;end
  else begin
   if(age_clock<AGE_PERIOD)age_clock<=age_clock+1'b1;
   if(since_wave<PERIOD)since_wave<=since_wave+1'b1;
   case(state)
    CLEAR:begin
     free_steps<=0;free_fires<=0;last_free<=0;autonomous<=0;since_wave<=0;active<=0;recent<=0;older<=0;cut<=0;ignore_negative<=0;
     mem[addr]<=0;synapse_obs[addr]<=0;synapse_reason[addr]<=0;synapse_meta[addr]<=0;addr<=addr+1'b1;
     live<=0;entries<=0;was<=0;previous<=0;observations<=0;conflicts<=0;inhibited<=0;seen_contradiction<=0;pruned<=0;cycles<=0;age_clock<=0;wave<=0;propagated<=0;witness<=0;
     if(addr<32)begin
      proto[dst]<=0;uses[dst]<=0;latency[dst]<=241;born_obs[dst]<=0;birth_distance[dst]<=0;birth_parent[dst]<=0;birth_meta[dst]<=0;birth_stimulus[dst]<=0;birth_reason[dst]<=0;birth_conflict[dst]<=0;
      propagation_count[dst]<=0;last_wave[dst]<=0;last_parent_mask[dst]<=0;last_prop_stimulus[dst]<=0;
     end
     if(addr<8)waves[addr[2:0]]<=0;
     if(addr==1023)begin state<=IDLE;if(operation==24)begin result<=0;done<=1;end end
    end
    IDLE:if(start)begin
     operation<=op;ev<=packet;addr<=0;index<=0;distance<=31;best<=0;winner<=0;winner_bit<=0;tied<=0;novel<=0;clash<=0;split<=0;overflow<=0;
     result<=128'hff;done<=1;
     case(op)
      0:result<={packet,8'h47,2'b0,live,observations,8'h01};
      16,17,18:if(packet[15:0]!=0&&(op!=18||(entries<32&&packet[23:16]!=0&&packet[31:24]!=0&&packet[39:32]>=1&&packet[39:32]<=3&&packet[47:40]!=0)))begin done<=0;state<=FIND;end
      19:result<={inhibited,conflicts,cycles,pruned,observations,2'b0,entries,2'b0,live,8'h13};
      20:begin addr<=packet[9:0];done<=0;state<=READ;end
      21:result<={seen_contradiction,32'd0,latency[packet[4:0]],{7'b0,inhibited[packet[4:0]]},uses[packet[4:0]],proto[packet[4:0]],packet[7:0],8'h15};
      22:begin
       if(packet[0])result<={propagated,w6,w5,w4};
       else result<={propagated,w2,w1,w0};
      end
      23:if(packet[7:0]!=0)begin manual<=1;rounds<=packet[7:0];done<=0;state<=AGING;end
      24:if(packet==88'h4247524f57544852455354)begin state<=CLEAR;done<=0;end
      25:begin done<=0;state<=REPORT;end
      26:result<={w7,w6,w3,w2};
      27:result<={active,propagated,16'b0,witness,6'b0,seen_contradiction};
      28:result<={active,last_free,free_fires,free_steps};
      // 29: cell recruitment evidence; 30: synapse update evidence; 31: propagation evidence.
      29:result<={16'b0,birth_meta[packet[4:0]],birth_stimulus[packet[4:0]][15:0],born_obs[packet[4:0]],3'b0,birth_parent[packet[4:0]],3'b0,birth_distance[packet[4:0]],birth_reason[packet[4:0]],birth_conflict[packet[4:0]][7:0],3'b0,packet[4:0],8'h1d};
      30:result<={32'b0,synapse_meta[packet[9:0]],synapse_obs[packet[9:0]],synapse_reason[packet[9:0]],6'b0,mem[packet[9:0]],6'b0,packet[9:0],8'h1e};
      31:result<={24'b0,last_parent_mask[packet[4:0]],last_prop_stimulus[packet[4:0]],propagation_count[packet[4:0]],last_wave[packet[4:0]],3'b0,packet[4:0],8'h1f};
     endcase
    end else if(age_clock>=AGE_PERIOD)begin state<=AGING;addr<=0;manual<=0;operation<=0;rounds<=1;end
    else if(since_wave>=PERIOD&&active!=0)begin
     autonomous<=1;addr<=0;total<=0;next_active<=0;since_wave<=0;state<=SUM;
    end
    FIND:if(index==live)state<=CHOOSE;else begin
     if(dist_now<distance)begin distance<=dist_now;best<=index[4:0];tied<=0;end
     else if(dist_now==distance)tied<=1;
     index<=index+1'b1;
    end
    CHOOSE:begin
     if(distance>1||tied)begin
      if(!learn||live==32)begin overflow<=learn;state<=REPORT;end
      else begin winner<=live[4:0];novel<=1;state<=teach?ADD:COMMIT;end
     end else begin winner<=best;state<=teach?ADD:COMMIT;end
    end
    ADD:begin entries<=entries+1'b1;state<=SCAN;end
    SCAN:state<=WAIT_C;
    WAIT_C:if(counter_done)begin
     if(scan_result[25]&&!seen_contradiction[winner])begin
      conflicts<=conflicts+1'b1;clash<=1;seen_contradiction[winner]<=1;witness<=scan_result[41:32];
      if(distance==1&&live<32)begin winner<=live[4:0];split<=1;novel<=1;end
      else inhibited[winner]<=1;
     end
     state<=COMMIT;
    end
    COMMIT:begin
     winner_bit<=target_bit;
     if(learn)begin
      if(novel)begin
       proto[winner]<=sense;uses[winner]<=1;live<=live+1'b1;
       born_obs[winner]<=observations+1'b1;birth_distance[winner]<=distance;
       birth_parent[winner]<=split?best:(live==0?5'd31:best);birth_meta[winner]<=event_meta;birth_stimulus[winner]<={16'b0,sense};
       birth_reason[winner]<=split?8'h02:8'h01;birth_conflict[winner]<=split?{4'b0,witness}:14'b0;
      end
      else if(uses[winner]!=65535)uses[winner]<=uses[winner]+1'b1;
      observations<=observations+1'b1;addr<=0;state<=LEARN;
     end else state<=REPORT;
    end
    LEARN:begin
     if(delta!=0)begin
      mem[addr]<={stable_w,limit(fast+delta)};synapse_obs[addr]<=observations;synapse_meta[addr]<=event_meta;
      synapse_reason[addr]<=((delta>0)?8'h01:8'h02)|(clash?8'h04:8'h00);
     end
     addr<=addr+1'b1;
     if(addr==1023)begin
      previous<=winner;was<=!inhibited[winner];
      if(observations[3:0]==0)begin state<=AGING;manual<=0;rounds<=1;end else state<=REPORT;
     end
    end
    AGING:begin
     mem[addr]<={limit(new_slow),limit(new_fast)};
     if((fast!=0||slow!=0)&&new_fast==0&&new_slow==0)pruned<=pruned+1'b1;
     addr<=addr+1'b1;
     if(addr==1023)begin
      cycles<=cycles+1'b1;rounds<=rounds-1'b1;
      if(rounds==1)begin
       if(manual)begin state<=IDLE;result<=128'h17;done<=1;end
       else if(operation==0)begin age_clock<=0;state<=IDLE;end
       else state<=REPORT;
      end
     end
    end
    READ:begin result<={80'b0,cycles,6'b0,mem[addr],6'b0,addr};done<=1;state<=IDLE;end
    REPORT:begin
     cut<=operation==25?ev[63:32]:0;ignore_negative<=operation==25&&ev[64];
     active<=stimulus;recent<=0;older<=0;propagated<=0;wave<=0;waves[0]<=stimulus;addr<=0;total<=0;next_active<=0;state<=SUM;
    end
    SUM:begin
     if(active[src]&&src<live&&(!ignore_negative||eff>0))total<=total+{{5{eff[6]}},eff};
     if(src==31)state<=FIRE;else addr<=addr+32;
    end
    FIRE:begin
     latency[dst]<=firetime;next_active<=next_mask;total<=0;
     if(dst==31)begin state<=LATCH;addr<=0;end else begin addr<={5'd0,dst+1'b1};state<=SUM;end
    end
    LATCH:begin
     for(j=0;j<32;j=j+1)begin
      if(next_active[j])begin
       propagation_count[j]<=propagation_count[j]+1'b1;last_wave[j]<={5'b0,wave}+1'b1;
       last_parent_mask[j]<=active;last_prop_stimulus[j]<=stimulus;
      end
     end
     older<=recent;recent<=active;active<=next_active;next_active<=0;
     if(autonomous)begin
      free_steps<=free_steps+1'b1;last_free<=active;if(next_active!=0)free_fires<=free_fires+1'b1;
      autonomous<=0;state<=IDLE;
     end else begin
      propagated<=propagated|next_active;
      if(wave<7)begin waves[wave+1'b1]<=next_active;wave<=wave+1'b1;state<=SUM;end
      else state<=FINAL;
     end
    end
    FINAL:begin
     result<={propagated,waves[1],waves[0],2'b0,live,3'b0,distance,3'b0,winner,3'b0,tied,overflow,split,clash,novel};
     done<=1;state<=IDLE;
    end
    default:state<=IDLE;
   endcase
  end
 end
endmodule
`default_nettype wire
